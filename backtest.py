"""Backtest: replay the bot's exact rules over a past month of 5-minute Nifty candles.

Runs the real Engine from nifty_watcher.py day by day (same ranges, filters, risk rating,
second-trade rule, ₹500 SL / ₹500 target, 2:45 exit) and writes the trades to backtest/.

Limits (stated in the report):
- Option premiums are modelled (delta 0.6 + time value that shrinks toward expiry). NSE keeps no
  free history of intraday option prices.
- Inside each 5-min candle the price is assumed to go open -> nearer extreme -> other extreme -> close.
- The market check can only use history that still exists: US, Asia, crude, India VIX, yesterday's
  candle and the gap. FII/DII flows and the option chain (PCR, OI) are not available for past days.
  Asian markets use their full-day change (the live bot sees them at 9:20), a small look-ahead.

Usage: python backtest.py --month 2026-11
"""
from __future__ import annotations

import argparse
import csv
import math
import tempfile
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

import pandas as pd

import nifty_watcher as nw

HERE = Path(__file__).resolve().parent
OUT = HERE / "backtest"
DAILY = ["^GSPC", "^IXIC", "^N225", "^HSI", "^KS11", "BZ=F", "^INDIAVIX"]
ASIA = {"^N225", "^HSI", "^KS11"}


# ---------------------------------------------------------------- data
def load_data(yf) -> dict:
    get = lambda s, p, i: nw.to_ist(yf.Ticker(s).history(period=p, interval=i, auto_adjust=False))  # noqa: E731
    data = {"nifty5": get("^NSEI", "60d", "5m"), "vix5": get("^INDIAVIX", "60d", "5m"), "daily": {}}
    for s in DAILY:
        data["daily"][s] = yf.Ticker(s).history(period="1y", interval="1d", auto_adjust=False)
    parts, end = [], datetime.now(nw.IST).date() + timedelta(days=1)
    for _ in range(4):
        start = end - timedelta(days=7)
        try:
            df = yf.Ticker("^NSEI").history(start=start.isoformat(), end=end.isoformat(),
                                            interval="1m", auto_adjust=False)
            if df is not None and not df.empty:
                parts.append(nw.to_ist(df))
        except Exception as exc:  # noqa: BLE001
            print("1-minute data not available for", start, end, exc)
        end = start
    one = pd.concat(parts).sort_index() if parts else pd.DataFrame()
    data["nifty1"] = one[~one.index.duplicated()] if not one.empty else one
    return data


def upto(df: pd.DataFrame, t: datetime) -> pd.DataFrame:
    """Candles already closed at time t (fast: the index is sorted)."""
    return df.iloc[: df.index.searchsorted(t - nw.CANDLE, side="right")]


class TimeYF:
    """A yfinance stand-in for MarketContext that only shows daily bars known on the morning of `day`."""

    def __init__(self, daily: dict, day: date):
        self.daily, self.day = daily, day

    def Ticker(self, symbol):  # noqa: N802 - mimics yfinance
        outer = self

        class T:
            def history(self, **_):
                df = outer.daily.get(symbol)
                if df is None or df.empty:
                    return pd.DataFrame()
                keep = [(i.date() <= outer.day) if symbol in ASIA else (i.date() < outer.day) for i in df.index]
                return df[keep].tail(10)
        return T()


def expiries(trading_days: list[date]) -> dict:
    """Weekly expiry = Tuesday, or the trading day before it when Tuesday is a holiday."""
    out, tset, last = {}, set(trading_days), max(trading_days)
    for d in trading_days:
        tue = d + timedelta(days=(1 - d.weekday()) % 7)
        e = tue
        if tue <= last and tue not in tset:        # Tuesday holiday: the trading day before it
            e = tue - timedelta(days=1)
            while e not in tset and e > d:
                e -= timedelta(days=1)
        out[d] = e
    return out


class ModelNSE:
    """Modelled option premium: time value (shrinks toward expiry) + 0.6 × how far in the money."""

    def __init__(self, expiry: date):
        self.exp, self.spot, self.now = expiry, None, None

    def time_value(self) -> float:
        end = datetime.combine(self.exp, dtime(15, 30), nw.IST)
        days = max((end - self.now).total_seconds() / 86400, 0)
        return 60 * math.sqrt(days + 0.3)

    def premium(self, strike, side):
        moneyness = (self.spot - strike) if side == "CE" else (strike - self.spot)
        return round(max(5.0, self.time_value() + 0.6 * moneyness), 2)

    def expiry(self):
        return self.exp.strftime("%d-%b-%Y")

    def chain(self):
        return None

    def fii_dii(self):
        return None


# ---------------------------------------------------------------- replay
def has_1m(data: dict, d: date) -> bool:
    one = data.get("nifty1")
    return one is not None and not one.empty and len(nw.rows_on(one, d)) >= 300


def run_day(d: date, data: dict, exp: date, mode: str, results: Path, log: list, order: str = "auto") -> None:
    """order (5-minute days only): auto = green candle low first, red candle high first;
    worst / best = the open trade's adverse / favourable extreme first."""
    n5 = data["nifty5"]
    day5 = nw.rows_on(n5, d)
    hist5 = n5[[i.date() <= d for i in n5.index]].sort_index()
    vix5 = nw.rows_on(data["vix5"], d) if not data["vix5"].empty else pd.DataFrame()
    vd = data["daily"].get("^INDIAVIX")
    vprev = None
    if vd is not None and not vd.empty:
        before = vd[[i.date() < d for i in vd.index]]
        vprev = float(before["Close"].iloc[-1]) if not before.empty else None

    cfg = nw.load_config(Path("/nonexistent"))
    sent = []

    class N(nw.Notifier):
        def send(self, text):
            sent.append(f"{clock['t']:%H:%M} {text}")

    clock = {"t": None}
    nse = ModelNSE(exp)
    ctx = nw.MarketContext(nse, HERE / "events.json", yf_module=TimeYF(data["daily"], d)) if mode == "check" else None
    eng = nw.Engine(cfg, N(cfg), nse, state_dir=Path(tempfile.mkdtemp()), persist=False,
                    results_path=results, context=ctx)

    def vix_at(t):
        if vix5 is None or vix5.empty:
            return None
        v = upto(vix5, t)
        return float(v["Close"].iloc[-1]) if not v.empty else (vprev if vprev else None)

    def tick(now, price) -> bool:
        clock["t"] = now
        nse.spot, nse.now = price, now
        eng.step(now, upto(hist5, now), price, vix_at(now), vprev)
        return bool(eng.st and eng.st.closed)

    def open_trade():
        tr = eng.st.trade if eng.st else None
        return tr if tr and not tr.get("outcome") else None

    if has_1m(data, d):   # real minute-by-minute prices, like the live bot sees them
        day1 = nw.rows_on(data["nifty1"], d)
        for m in day1.index:
            if tick(m + timedelta(minutes=1, seconds=5), float(day1.loc[m, "Close"])):
                break
    else:
        for s in day5.index:
            o, h, lo, c = (float(day5.loc[s, k]) for k in ("Open", "High", "Low", "Close"))
            if tick(s + timedelta(minutes=1, seconds=5), o):
                break
            tr = open_trade()
            if tr and order != "auto":
                bad, good = (lo, h) if tr["side"] == "CALL" else (h, lo)
                rest = [bad, good, c] if order == "worst" else [good, bad, c]
            else:
                rest = [lo, h, c] if c >= o else [h, lo, c]
            done = False
            for k, price in enumerate(rest):
                if tick(s + timedelta(minutes=2 + k, seconds=5), price):
                    done = True
                    break
            if done:
                break
    if eng.st and not eng.st.closed:   # end of data: close whatever is left
        end = datetime.combine(d, dtime(15, 0), nw.IST)
        clock["t"] = end
        eng._finish_day(eng.st, end, eng.st.day_outcome or "NO_TRADE", eng.st.day_note or "end of data")
    log.append(f"\n===== {d:%a %d %b %Y} (expiry {exp:%d %b})")
    log.extend(sent)


# ---------------------------------------------------------------- report
def read_rows(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def summarize(rows: list[dict], shadows: list[dict], days: list[date], title: str) -> str:
    trades = [r for r in rows if r["outcome"] in nw.Engine.TRADE_OUTCOMES]
    net = [float(r["pnl_net"]) for r in trades]
    wins = sum(1 for x in net if x > 0)
    lines = [f"## {title}", ""]
    if not trades:
        lines.append(f"No trades in {len(days)} trading days.")
        return "\n".join(lines)
    eq, peak, dd, streak, worst = 0.0, 0.0, 0.0, 0, 0
    for x in net:
        eq += x; peak = max(peak, eq); dd = min(dd, eq - peak)
        streak = streak + 1 if x <= 0 else 0; worst = max(worst, streak)
    by_out = {k: sum(1 for r in trades if r["outcome"] == k) for k in nw.Engine.TRADE_OUTCOMES}
    seconds = [r for r in trades if str(r.get("note", "")).startswith("2nd trade")]
    traded_days = len({r["date"] for r in trades})
    lines += [
        f"- Trading days: {len(days)} | days with a trade: {traded_days} | trades: {len(trades)}",
        f"- Wins / losses: {wins} / {len(trades) - wins} | win rate {100 * wins / len(trades):.0f}% (needs ~55%)",
        f"- Net P&L after ~₹50 charges per trade: **{nw.rupees(sum(net))}** (gross {nw.rupees(sum(float(r['pnl_gross']) for r in trades))})",
        f"- Exits: target {by_out['TARGET']}, SL {by_out['STOP']}, setup failed {by_out['BROKEN']}, 2:45 {by_out['TIME']}",
        f"- Worst drawdown: {nw.rupees(dd)} | longest losing run: {worst} trade(s)",
        f"- Second trades (after a morning win, LOW risk): {len(seconds)}",
        f"- Risk rating: " + " | ".join(
            f"{lv} {sum(1 for r in trades if r['risk'] == lv and float(r['pnl_net']) > 0)}/"
            f"{sum(1 for r in trades if r['risk'] == lv)} wins" for lv in ("LOW", "MEDIUM", "HIGH")
            if any(r["risk"] == lv for r in trades)),
        "", "| Date | Trade | In → out | Exit | Net |", "|---|---|---|---|---|",
    ]
    for r in rows:
        if r["outcome"] in nw.Engine.TRADE_OUTCOMES:
            tag = " (2nd)" if str(r.get("note", "")).startswith("2nd") else ""
            lines.append(f"| {r['date']} | {r['side']} {r['option'].split(' ', 1)[1]}{tag} | "
                         f"{r['entry_time']} ₹{r['entry_prem']} → {r['exit_time']} ₹{r['exit_prem']} | "
                         f"{r['outcome']} | {nw.rupees(float(r['pnl_net']))} |")
        else:
            lines.append(f"| {r['date']} | no trade | {r['note']} | {r['outcome']} | ₹0 |")
    if shadows:
        won = sum(1 for s in shadows if float(s["pnl"] or 0) > 50)
        lines += ["", f"Blocked signals: {len(shadows)} ({won} would have won, {len(shadows) - won} would not)."]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", default="", help="YYYY-MM (default: last full month)")
    ap.add_argument("--start", default="", help="YYYY-MM-DD: test a date range instead of a month")
    ap.add_argument("--end", default="", help="YYYY-MM-DD (default: yesterday)")
    args = ap.parse_args()
    today = datetime.now(nw.IST).date()
    if args.start:
        start = date.fromisoformat(args.start)
        end = date.fromisoformat(args.end) if args.end else today - timedelta(days=1)
    else:
        if args.month:
            y, m = map(int, args.month.split("-"))
        else:
            first = today.replace(day=1) - timedelta(days=1)
            y, m = first.year, first.month
        start = date(y, m, 1)
        end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    month = f"{y}-{m:02d}" if not args.start else f"{start}_to_{end}"

    import yfinance as yf
    data = load_data(yf)
    n5 = data["nifty5"]
    all_days = sorted({i.date() for i in n5.index if i.weekday() < 5})
    all_days = [d for d in all_days if len(nw.rows_on(n5, d)) >= 60]   # skip special/short sessions
    days = [d for d in all_days if start <= d <= end]
    if not days:
        raise SystemExit(f"No 5-minute data for {month} (Yahoo keeps about 60 days).")
    exp = expiries(all_days)

    OUT.mkdir(exist_ok=True)
    (OUT / "data").mkdir(exist_ok=True)
    n5[[start <= i.date() <= end for i in n5.index]].to_csv(OUT / "data" / f"NSEI_5m_{month}.csv")

    n1 = sum(1 for d in days if has_1m(data, d))
    report = [f"# Backtest {days[0]:%d %b} to {days[-1]:%d %b %Y}: the bot's exact rules on {len(days)} trading days",
              "", f"Run {datetime.now(nw.IST):%d %b %Y %H:%M} IST. 1 lot (65), SL −₹500, target +₹500, "
              "exit by 2:45, second trade only after a morning target and only if LOW risk.",
              f"Price data: real 1-minute candles on {n1} day(s), 5-minute candles on {len(days) - n1} day(s).", ""]
    for mode, title in (("check", "A. Full bot (with the morning market check)"),
                        ("core", "B. Chart rules only (no market check)")):
        res = OUT / f"{month}_{mode}.csv"
        for p in (res, res.with_name("shadows.csv")):
            if p.exists():
                p.unlink()
        log: list[str] = []
        for d in days:
            run_day(d, data, exp[d], mode, res, log)
        sh = res.with_name("shadows.csv")
        shadows = read_rows(sh)
        if sh.exists():
            sh.rename(OUT / f"{month}_{mode}_blocked.csv")
        (OUT / f"{month}_{mode}_messages.txt").write_text("\n".join(log), encoding="utf-8")
        report += [summarize(read_rows(res), shadows, days, title)]
        five = [d for d in days if not has_1m(data, d)]
        if five:
            nets = {}
            for order in ("worst", "best"):
                tmp = Path(tempfile.mkdtemp()) / "r.csv"
                for d in days:
                    run_day(d, data, exp[d], mode, tmp, [], order)
                tr = [r for r in read_rows(tmp) if r["outcome"] in nw.Engine.TRADE_OUTCOMES]
                nets[order] = (sum(float(r["pnl_net"]) for r in tr), sum(1 for r in tr if float(r["pnl_net"]) > 0), len(tr))
            w, b = nets["worst"], nets["best"]
            report += ["", f"- **Range** (5-minute days: the order of high/low inside a candle is unknown): "
                           f"worst case {nw.rupees(w[0])} ({w[1]}/{w[2]} wins), best case {nw.rupees(b[0])} "
                           f"({b[1]}/{b[2]} wins)"]
        report += [""]
    report += ["## Limits", "",
               "- Option prices are modelled (delta 0.6 plus time value shrinking to expiry), not real NSE prices.",
               "- On 5-minute days the order of high and low inside a candle is unknown: the main result assumes "
               "low-first on green candles and high-first on red ones, and the range shows worst and best cases.",
               "- The market check had no FII/DII or option-chain data for past days, and Asia uses full-day moves.",
               "- Real fills, slippage and missed alerts are not included. Past results don't predict future ones."]
    (OUT / f"{month}_report.md").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
