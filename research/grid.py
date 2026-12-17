"""Strategy grid on 1-minute Nifty 2017-2026 with modelled ITM option premiums.

Every strategy = a signal rule (at most one entry per day) + an exit rule (SL ₹, target ₹ or none,
last exit time). P&L is 1 lot (65) after ₹90 cost per trade (charges + bid/ask slippage).
"""
from __future__ import annotations

import itertools
import json
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, "/home/claude/research/work")
import bt  # noqa: E402

N = bt.N
O, H, L, C = bt.O, bt.H, bt.L, bt.C

# ---- 5-minute bars and a continuous 20-EMA on 5-min closes
H5 = H.reshape(N, 75, 5).max(2)
L5 = L.reshape(N, 75, 5).min(2)
C5 = C.reshape(N, 75, 5)[:, :, -1]
EMA5 = bt.ema(C5.reshape(-1), 20).reshape(N, 75)
# running mean price of the day (a volume-free VWAP stand-in)
TWAP = np.cumsum(C, 1) / np.arange(1, 376)


def filt_ok(i, b, call, f):
    """Filter at 5-min bar b of day i (bar b just closed)."""
    if f == "none":
        return True
    ok = True
    if "ema" in f:
        ok &= (C5[i, b] > EMA5[i, b]) if call else (C5[i, b] < EMA5[i, b])
    if "gap" in f:
        g = bt.gap[i]
        ok &= (not np.isnan(g)) and abs(g) < 1.0 and ((g > 0) if call else (g < 0))
    if "prev" in f:
        ok &= (C5[i, b] > bt.prev_close[i]) if call else (C5[i, b] < bt.prev_close[i])
    if "twap" in f:
        m = 5 * b + 4
        ok &= (C[i, m] > TWAP[i, m]) if call else (C[i, m] < TWAP[i, m])
    return bool(ok)


# ---------------------------------------------------------------- signal rules
def orb(orl, buf, wend, f, wmin=0, wmax=1e9, start_bar=None, src="day"):
    """Range = first `orl` minutes (or 11:30-1:00 for src='mid'); first 5-min close beyond it (± buf)."""
    out = []
    for i in range(N):
        if src == "day":
            b0, b1 = 0, orl // 5
        else:
            b0, b1 = 27, 45            # 11:30-13:00
        hi, lo = H5[i, b0:b1].max(), L5[i, b0:b1].min()
        w = hi - lo
        if not (wmin <= w <= wmax):
            continue
        for b in range(b1, min(wend // 5, 75)):
            c = C5[i, b]
            call = c >= hi + buf
            put = c <= lo - buf
            if not (call or put):
                continue
            if filt_ok(i, b, call, f):
                m = 5 * b + 5
                if m < 370:
                    out.append((i, m, bool(call)))
            break                         # only the first breakout of the window counts
    return out


def orb_any(orl, buf, wend, f, wmin=0, wmax=1e9):
    """Like orb, but if the first breakout fails the filter, a later one may still be taken."""
    out = []
    for i in range(N):
        b1 = orl // 5
        hi, lo = H5[i, :b1].max(), L5[i, :b1].min()
        if not (wmin <= hi - lo <= wmax):
            continue
        for b in range(b1, min(wend // 5, 75)):
            c = C5[i, b]
            call, put = c >= hi + buf, c <= lo - buf
            if (call or put) and filt_ok(i, b, call, f):
                out.append((i, 5 * b + 5, bool(call)))
                break
    return out


def prevday(buf, start, wend, f):
    out = []
    for i in range(1, N):
        ph, pl = bt.prev_high[i], bt.prev_low[i]
        if bt.O[i, 0] > ph or bt.O[i, 0] < pl:      # opened outside yesterday's range: skip
            continue
        for b in range(start // 5, wend // 5):
            c = C5[i, b]
            call, put = c >= ph + buf, c <= pl - buf
            if (call or put) and filt_ok(i, b, call, f):
                out.append((i, 5 * b + 5, bool(call)))
                break
    return out


def gap_rule(g, mode, at):
    out = []
    for i in range(1, N):
        x = bt.gap[i]
        if np.isnan(x) or abs(x) < g or abs(x) > 2.5:
            continue
        up = x > 0
        call = up if mode == "follow" else (not up)
        out.append((i, at, bool(call)))
    return out


def first_move(nmin, pts, f):
    out = []
    for i in range(N):
        mv = C[i, nmin - 1] - O[i, 0]
        if abs(mv) < pts:
            continue
        call = mv > 0
        b = nmin // 5 - 1
        if filt_ok(i, b, call, f):
            out.append((i, nmin, bool(call)))
    return out


def trend_pm(at, pts, f):
    out = []
    for i in range(N):
        mv = C[i, at - 1] - O[i, 0]
        if abs(mv) < pts:
            continue
        call = mv > 0
        if filt_ok(i, at // 5 - 1, call, f):
            out.append((i, at, bool(call)))
    return out


def fade_first(nmin, pts):
    out = []
    for i in range(N):
        mv = C[i, nmin - 1] - O[i, 0]
        if abs(mv) >= pts:
            out.append((i, nmin, bool(mv < 0)))
    return out


def failed_breakout(orl, wend):
    """Price breaks the opening range, then closes back inside: trade the other way."""
    out = []
    for i in range(N):
        b1 = orl // 5
        hi, lo = H5[i, :b1].max(), L5[i, :b1].min()
        state = 0
        for b in range(b1, wend // 5):
            c = C5[i, b]
            if state == 0:
                if c > hi:
                    state = 1
                elif c < lo:
                    state = -1
            elif state == 1 and c < hi:
                out.append((i, 5 * b + 5, False)); break
            elif state == -1 and c > lo:
                out.append((i, 5 * b + 5, True)); break
    return out


def signal_sets():
    S = {}
    for orl, buf, wend, f in itertools.product([5, 15, 30, 60], [0, 5], [135, 225, 315],
                                               ["none", "ema", "gap", "prev", "twap", "ema+prev", "ema+gap"]):
        if orl >= wend:
            continue
        S[f"ORB{orl} buf{buf} until{wend} {f}"] = ("orb", (orl, buf, wend, f))
        S[f"ORBany{orl} buf{buf} until{wend} {f}"] = ("orb_any", (orl, buf, wend, f))
    for f in ["none", "ema", "prev"]:
        S[f"ORB30 25-180 until135 {f}"] = ("orb", (30, 5, 135, f, 25, 180))
        S[f"MID until315 {f}"] = ("orb", (0, 5, 315, f, 25, 180, None, "mid"))
    for buf, start, wend, f in itertools.product([0, 10], [15, 30], [135, 225, 315], ["none", "ema", "twap"]):
        S[f"PDHL buf{buf} from{start} until{wend} {f}"] = ("prevday", (buf, start, wend, f))
    for g, mode, at in itertools.product([0.3, 0.5, 0.8], ["follow", "fade"], [5, 15, 30]):
        S[f"GAP{g} {mode} at{at}"] = ("gap", (g, mode, at))
    for nmin, pts, f in itertools.product([15, 30, 60], [20, 40, 60, 90], ["none", "ema", "gap"]):
        S[f"FIRST{nmin} {pts}pts {f}"] = ("first", (nmin, pts, f))
        S[f"FADE{nmin} {pts}pts"] = ("fade", (nmin, pts))
    for at, pts, f in itertools.product([225, 285], [40, 80, 120], ["none", "twap"]):
        S[f"TREND@{at} {pts}pts {f}"] = ("trend", (at, pts, f))
    for orl, wend in itertools.product([15, 30], [135, 225]):
        S[f"FAILBO{orl} until{wend}"] = ("failbo", (orl, wend))
    return S


FN = {"orb": orb, "orb_any": orb_any, "prevday": prevday, "gap": gap_rule, "first": first_move,
      "fade": fade_first, "trend": trend_pm, "failbo": failed_breakout}

# ---------------------------------------------------------------- exits on all trades at once
SLS = [300, 500, 750, 1000]
TGTS = [None, 500, 750, 1000, 1500, 2000, 3000]
TMAX = [330, 360]       # 2:45 PM, 3:15 PM
W = 372                 # max path columns
_cache: dict = {}


def mats(trades):
    """Per-trade running max of favourable premium, running min of adverse premium, close premium."""
    n = len(trades)
    RF = np.full((n, W), -np.inf); RA = np.full((n, W), np.inf); PC = np.full((n, W), np.nan)
    P0 = np.zeros(n); M0 = np.zeros(n, dtype=int)
    for r, (i, m, call) in enumerate(trades):
        key = (i, m, call)
        if key not in _cache:
            p0, fav, adv, pc, ms = bt.path(i, m, call, end=370)
            if len(_cache) > 60000:
                _cache.clear()
            _cache[key] = (p0, np.maximum.accumulate(fav).astype(np.float32),
                           np.minimum.accumulate(adv).astype(np.float32), pc.astype(np.float32))
        p0, rf, ra, pc = _cache[key]
        k = rf.size
        RF[r, :k], RA[r, :k], PC[r, :k] = rf, ra, pc
        P0[r], M0[r] = p0, m
    return P0, M0, RF, RA, PC


def eval_exits(trades):
    P0, M0, RF, RA, PC = mats(trades)
    cols = np.arange(W)
    res = {}
    for tmax in TMAX:
        last = tmax - M0                          # last column index allowed per trade
        valid = last >= 0
        lim = cols[None, :] <= last[:, None]
        rf = np.where(lim, RF, -np.inf); ra = np.where(lim, RA, np.inf)
        pc_last = PC[np.arange(len(P0)), np.clip(last, 0, W - 1)]
        for sl in SLS:
            hit_sl = ra <= (P0 - sl / bt.LOT)[:, None]
            any_sl = hit_sl.any(1); first_sl = np.where(any_sl, hit_sl.argmax(1), 10 ** 6)
            for tg in TGTS:
                if tg is None:
                    first_tg = np.full(len(P0), 10 ** 6)
                else:
                    hit_tg = rf >= (P0 + tg / bt.LOT)[:, None]
                    first_tg = np.where(hit_tg.any(1), hit_tg.argmax(1), 10 ** 6)
                sl_first = (first_sl < 10 ** 6) & (first_sl <= first_tg)
                tg_first = (first_tg < 10 ** 6) & (first_tg < first_sl)
                pnl = np.select([sl_first, tg_first], [-float(sl), float(tg or 0)], (pc_last - P0) * bt.LOT)
                pnl = pnl - bt.COST
                res[(sl, tg, tmax)] = np.where(valid, pnl, np.nan)
    return res


def summarize(trades, pnl):
    ok = ~np.isnan(pnl)
    idx = np.array([t[0] for t in trades])[ok]
    p = pnl[ok]
    yrs = bt.YEAR[idx]; mon = bt.MONTH[idx]
    tr = yrs <= 2022
    s_all = bt.stats(p, yrs, mon)
    s_tr = bt.stats(p[tr], yrs[tr], mon[tr]); s_te = bt.stats(p[~tr], yrs[~tr], mon[~tr])
    return s_all, s_tr, s_te


def main():
    S = signal_sets()
    print(len(S), "signal sets x", len(SLS) * len(TGTS) * len(TMAX), "exits")
    rows = []
    t0 = time.time()
    for k, (name, (kind, args)) in enumerate(S.items()):
        trades = FN[kind](*args)
        if len(trades) < 100:
            continue
        ex = eval_exits(trades)
        for (sl, tg, tmax), pnl in ex.items():
            a, tr, te = summarize(trades, pnl)
            if a["n"] < 100:
                continue
            rows.append({"strategy": name, "family": kind, "sl": sl, "tgt": tg if tg else 0, "tmax": tmax,
                         "n": a["n"], "net": a["net"], "win": a["win"], "avg": a["avg"], "dd": a["dd"],
                         "pos_months": a["pos_months"], "pos_years": a["pos_years"],
                         "train_net": tr.get("net", 0), "train_n": tr.get("n", 0), "train_avg": tr.get("avg", 0),
                         "test_net": te.get("net", 0), "test_n": te.get("n", 0), "test_avg": te.get("avg", 0),
                         "test_win": te.get("win", 0), "test_dd": te.get("dd", 0),
                         "years": json.dumps(a["years"])})
        if k % 25 == 0:
            print(k, name, len(trades), "trades", round(time.time() - t0), "s", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv("/home/claude/research/work/grid_results.csv", index=False)
    print("configs", len(df), "time", round(time.time() - t0), "s")


if __name__ == "__main__":
    main()
