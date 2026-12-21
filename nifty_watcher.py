#!/usr/bin/env python3
"""
Nifty Watcher: a read-only Nifty 50 intraday alert bot that messages you on Telegram.

What it does
  * Watches Nifty 50 (5-minute candles) and India VIX every minute, 9:15 AM to 3:00 PM IST, Mon-Fri.
  * Morning: builds the opening range (9:15-9:45) and watches for a breakout until 11:30.
  * Afternoon: builds the midday range (11:30-1:00) and watches for a breakout until 2:30.
  * Sends Telegram alerts:
        GET READY  - Nifty is close to a trigger and the filters agree
        ENTER NOW  - a 5-minute candle closed past the trigger and the filters agree
        EXIT       - target / stop reached, setup broken, or 2:45 PM
  * At most ONE entry signal per day. After a stop, the day is over.
  * It never logs in to any broker and never places orders. You trade in Groww yourself.

Data
  * Nifty 50 (^NSEI) and India VIX (^INDIAVIX) from Yahoo Finance (free, public, may lag ~1 min).
  * Option premiums from NSE's public option chain (best effort; if NSE blocks the request the
    alerts still work and tell you to read the premium in Groww).

Usage
  python nifty_watcher.py --get-chat-id      find your Telegram chat id
  python nifty_watcher.py --test             check data + send a test Telegram message
  python nifty_watcher.py --replay 2026-12-07   replay a past day (last ~60 days) to see the alerts
  python nifty_watcher.py                    run live (leave it running during market hours)
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import os
import signal
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

IST = ZoneInfo("Asia/Kolkata")
HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- session times (IST)
SESSION_START, SESSION_END = dtime(9, 14), dtime(15, 0)
OR_START, OR_END = dtime(9, 15), dtime(9, 45)        # opening range
AM_START, AM_END = dtime(9, 45), dtime(11, 30)       # morning entry window
MID_START, MID_END = dtime(11, 30), dtime(13, 0)     # midday range
PM_START, PM_END = dtime(13, 0), dtime(14, 30)       # afternoon entry window
EXIT_WARN, HARD_EXIT = dtime(14, 40), dtime(14, 45)  # exit reminder / hard exit
HOLIDAY_CHECK = dtime(9, 40)
F15_DECIDE = dtime(9, 30)                              # FIRST15 decides after the 9:25 candle closes
F15_READY_FROM = dtime(9, 22)                          # FIRST15 "get ready" window (9:22-9:29)
CANDLE = timedelta(minutes=5)

log = logging.getLogger("nifty_watcher")


# ================================================================ config
DEFAULTS = {
    "TELEGRAM_BOT_TOKEN": "",
    "TELEGRAM_CHAT_ID": "",
    "LOT_SIZE": "65",
    "RISK_RUPEES": "500",
    "TARGET_RUPEES": "500",
    "STRIKE_STEP": "50",
    "STRIKE_MODE": "ITM1",          # ITM1 (1 strike in the money) or ATM
    "BREAKOUT_BUFFER": "5",         # a 5-min close must be this many points past the range
    "READY_DISTANCE": "15",         # send GET READY when Nifty is within this many points of the trigger
    "MAX_CHASE": "35",              # no entry if the breakout candle closes this far past the range
    "MIN_RANGE": "25",              # skip a window if its range is narrower than this (points)
    "MAX_RANGE": "180",             # skip a window if its range is wider than this (points)
    "EMA_PERIOD": "20",             # trend filter on 5-min closes
    "VIX_MAX_RISE_FOR_CALL": "3.0", # % vs previous close; VIX rising more than this blocks calls
    "VIX_MAX_FALL_FOR_PUT": "3.0",  # % vs previous close; VIX falling more than this blocks puts
    "DELTA_ESTIMATE": "0.6",        # only used when the live premium is unavailable
    "USE_NSE_PREMIUM": "1",
    "POLL_SECONDS": "60",
    "CHARGES_RUPEES": "50",
    "SL_COMPARE": "750,1000",       # what-if SLs tracked silently for the paper scorecard
    "SECOND_TRADE": "1",            # after a morning TARGET, allow one LOW-risk afternoon trade (ORB mode)
    # Strategy. FIRST15 (default) = follow a strong first 15 minutes; it held up in a 2017-2026 backtest.
    # ORB = the old opening-range breakout with +₹500/−₹500 (lost money every year in that backtest).
    "STRATEGY": "FIRST15",
    "F15_PCT": "0.3",               # first 15 minutes must move at least this % (0.3% ≈ 77 pts at 25,600)
    "F15_SL_RUPEES": "1000",        # stop-loss for FIRST15 trades (₹ on 1 lot)
    "F15_TARGET_RUPEES": "0",       # target for FIRST15 trades; 0 = no target, hold to 2:45
    # (real option prices 2021-26: the ₹750/₹750 version lost money; no target did better in 2024-26 only)
    "F15_LAST_ENTRY": "09:40",      # don't enter later than this (the edge is measured at 9:30)
    # Which 9:30 signals to trade. On real option prices 2021-26, PUT signals lost money in both halves
    # (−₹448 then +₹10 a trade) while CALL signals made money in both (+₹365 then +₹599). BOTH / CALL / PUT.
    "F15_SIDES": "CALL",
    # 3 PM rule (late-day momentum, Gao et al. 2018; Baltussen et al. 2021): at 3:00, if Nifty is at least
    # L30_PCT away from yesterday's close, buy that way; SL only; sell at 3:15 (Groww squares off at 3:20).
    # Switched off: on real option prices (2021-26) it lost money once you buy a minute late.
    "L30": "0",
    "L30_PCT": "0.8",
    "L30_SL_RUPEES": "500",
    # 2 PM expiry rule (best option-buying rule on real option prices 2021-26): on EXPIRY DAY only, at 2:00 PM,
    # if Nifty is at least X2PM_PCT away from today's open, buy 1-ITM that way; NO stop-loss; target
    # X2PM_TARGET_RUPEES; sell at 3:00 PM if the target isn't hit.
    "X2PM": "1",
    "X2PM_PCT": "0.5",
    "X2PM_TARGET_RUPEES": "1500",
}


@dataclass
class Config:
    token: str
    chat_id: str
    lot: int
    risk: float
    target: float
    step: int
    strike_mode: str
    buffer: float
    ready_dist: float
    max_chase: float
    min_range: float
    max_range: float
    ema_period: int
    vix_max_rise_call: float
    vix_max_fall_put: float
    delta_est: float
    use_nse: bool
    poll: int
    charges: float
    sl_compare: tuple = ()
    second_trade: bool = True
    strategy: str = "FIRST15"
    f15_pct: float = 0.3
    f15_sl: float = 750.0
    f15_target: float = 750.0
    f15_last_entry: str = "09:40"
    f15_sides: str = "CALL"
    l30: bool = True
    l30_pct: float = 0.8
    l30_sl: float = 500.0
    x2pm: bool = True
    x2pm_pct: float = 0.5
    x2pm_target: float = 1500.0

    @property
    def sl_pts(self) -> float:      # premium points that equal the rupee risk on 1 lot
        return self.risk / self.lot

    @property
    def tgt_pts(self) -> float:     # premium points that equal the rupee target on 1 lot
        return self.target / self.lot


def load_config(path: Path) -> Config:
    values = dict(DEFAULTS)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            values[key.strip()] = val.split(" #")[0].strip().strip('"').strip("'")
    for key in DEFAULTS:                      # environment variables win
        if os.environ.get(key):
            values[key] = os.environ[key]
    return Config(
        token=values["TELEGRAM_BOT_TOKEN"],
        chat_id=values["TELEGRAM_CHAT_ID"],
        lot=int(values["LOT_SIZE"]),
        risk=float(values["RISK_RUPEES"]),
        target=float(values["TARGET_RUPEES"]),
        step=int(values["STRIKE_STEP"]),
        strike_mode=values["STRIKE_MODE"].upper(),
        buffer=float(values["BREAKOUT_BUFFER"]),
        ready_dist=float(values["READY_DISTANCE"]),
        max_chase=float(values["MAX_CHASE"]),
        min_range=float(values["MIN_RANGE"]),
        max_range=float(values["MAX_RANGE"]),
        ema_period=int(values["EMA_PERIOD"]),
        vix_max_rise_call=float(values["VIX_MAX_RISE_FOR_CALL"]),
        vix_max_fall_put=float(values["VIX_MAX_FALL_FOR_PUT"]),
        delta_est=float(values["DELTA_ESTIMATE"]),
        use_nse=values["USE_NSE_PREMIUM"] not in ("0", "false", "False", "no"),
        poll=int(values["POLL_SECONDS"]),
        charges=float(values["CHARGES_RUPEES"]),
        sl_compare=tuple(float(x) for x in values["SL_COMPARE"].split(",") if x.strip()),
        second_trade=values["SECOND_TRADE"] not in ("0", "false", "False", "no"),
        strategy=values["STRATEGY"].upper(),
        f15_pct=float(values["F15_PCT"]),
        f15_sl=float(values["F15_SL_RUPEES"]),
        f15_target=float(values["F15_TARGET_RUPEES"]),
        f15_last_entry=values["F15_LAST_ENTRY"],
        f15_sides=values["F15_SIDES"].upper(),
        l30=values["L30"] not in ("0", "false", "False", "no"),
        l30_pct=float(values["L30_PCT"]),
        l30_sl=float(values["L30_SL_RUPEES"]),
        x2pm=values["X2PM"] not in ("0", "false", "False", "no"),
        x2pm_pct=float(values["X2PM_PCT"]),
        x2pm_target=float(values["X2PM_TARGET_RUPEES"]),
    )


# ================================================================ Telegram
class Notifier:
    def __init__(self, cfg: Config, dry: bool = False):
        self.cfg = cfg
        self.dry = dry

    def send(self, text: str) -> None:
        log.info("ALERT:\n%s", text)
        if self.dry or not (self.cfg.token and self.cfg.chat_id):
            print("\n" + text + "\n" + "-" * 40)
            return
        url = f"https://api.telegram.org/bot{self.cfg.token}/sendMessage"
        # TELEGRAM_CHAT_ID can hold several ids separated by commas (you, a friend, a group)
        for chat_id in [c.strip() for c in self.cfg.chat_id.split(",") if c.strip()]:
            for attempt in range(3):
                try:
                    r = requests.post(
                        url,
                        data={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
                        timeout=10,
                    )
                    if r.ok:
                        break
                    log.warning("Telegram error for %s: %s %s", chat_id, r.status_code, r.text[:200])
                    if r.status_code in (400, 403):
                        break  # e.g. that person hasn't tapped Start on the bot yet
                except requests.RequestException as exc:
                    log.warning("Telegram send to %s failed (%s), retrying", chat_id, exc)
                time.sleep(2)


# ================================================================ market data
def to_ist(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close"])
    df = df.copy()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(IST)
    return df[["Open", "High", "Low", "Close"]].dropna()


def closed_only(df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Keep only 5-minute candles that have fully closed by `now`."""
    if df.empty:
        return df
    mask = [(idx + CANDLE) <= now for idx in df.index]
    return df[mask]


def rows_on(df: pd.DataFrame, day: date) -> pd.DataFrame:
    if df.empty:
        return df
    return df[[idx.date() == day for idx in df.index]]


def rows_between(df: pd.DataFrame, start: dtime, end: dtime) -> pd.DataFrame:
    if df.empty:
        return df
    return df[[start <= idx.time() < end for idx in df.index]]


class YahooSource:
    NIFTY = "^NSEI"
    VIX = "^INDIAVIX"

    def __init__(self):
        import yfinance as yf  # imported here so --help works without it
        self.yf = yf

    def _hist(self, symbol: str, period: str, interval: str) -> pd.DataFrame:
        return to_ist(self.yf.Ticker(symbol).history(period=period, interval=interval, auto_adjust=False,
                                                    timeout=15))

    def candles_5m(self, now: datetime) -> pd.DataFrame:
        return closed_only(self._hist(self.NIFTY, "5d", "5m"), now)

    def last_price(self) -> Optional[float]:
        df = self._hist(self.NIFTY, "1d", "1m")
        return float(df["Close"].iloc[-1]) if not df.empty else None

    def vix(self, today: date) -> tuple[Optional[float], Optional[float]]:
        daily = self._hist(self.VIX, "10d", "1d")
        before = daily[[idx.date() < today for idx in daily.index]] if not daily.empty else daily
        prev_close = float(before["Close"].iloc[-1]) if not before.empty else None
        intraday = self._hist(self.VIX, "1d", "1m")
        intraday = rows_on(intraday, today)
        if not intraday.empty:
            return float(intraday["Close"].iloc[-1]), prev_close
        today_rows = rows_on(daily, today)
        last = float(today_rows["Close"].iloc[-1]) if not today_rows.empty else prev_close
        return last, prev_close


class NSEOptions:
    """Best-effort reader of NSE's public Nifty option chain (no login). Returns None on any failure."""

    BASE = "https://www.nseindia.com"

    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nseindia.com/option-chain",
        })
        self.warmed_at = 0.0
        self.cache: Optional[dict] = None
        self.cache_at = 0.0
        self.failures = 0
        self.last_fail = 0.0

    def _warm(self) -> None:
        self.s.get(self.BASE + "/option-chain", timeout=10)
        self.warmed_at = time.time()

    def _get(self, path: str, params: dict) -> dict:
        if time.time() - self.warmed_at > 240:
            self._warm()
        r = self.s.get(self.BASE + path, params=params, timeout=10)
        if r.status_code in (401, 403):
            self._warm()
            r = self.s.get(self.BASE + path, params=params, timeout=10)
        r.raise_for_status()
        return r.json()

    def index_prev_close(self) -> Optional[float]:
        """Yesterday's official NIFTY 50 close from NSE (None if unavailable)."""
        try:
            for row in self._get("/api/allIndices", {}).get("data", []):
                if row.get("index") == "NIFTY 50" and row.get("previousClose"):
                    return float(row["previousClose"])
        except Exception:  # noqa: BLE001
            return None
        return None

    def index_open(self) -> Optional[float]:
        """Today's official NIFTY 50 open from NSE (None if unavailable)."""
        try:
            for row in self._get("/api/allIndices", {}).get("data", []):
                if row.get("index") == "NIFTY 50" and row.get("open"):
                    return float(row["open"])
        except Exception:  # noqa: BLE001
            return None
        return None

    @staticmethod
    def _parse(data: dict) -> Optional[dict]:
        rec = (data or {}).get("records", {}) or {}
        expiries = rec.get("expiryDates") or []
        nearest = expiries[0] if expiries else None
        rows: dict[int, dict[str, float]] = {}
        for item in rec.get("data", []) or []:
            exp = item.get("expiryDate") or item.get("expiryDates")
            if nearest and exp and exp != nearest:
                continue
            try:
                strike = int(float(item.get("strikePrice")))
            except (TypeError, ValueError):
                continue
            row = rows.setdefault(strike, {})
            for side in ("CE", "PE"):
                leg = item.get(side) or {}
                if leg.get("lastPrice") not in (None, 0, 0.0):
                    row[side] = float(leg["lastPrice"])
                try:
                    row[f"{side}_OI"] = float(leg.get("openInterest") or 0)
                    row[f"{side}_VOL"] = float(leg.get("totalTradedVolume") or 0)
                except (TypeError, ValueError):
                    pass
        if not rows:
            return None
        total_vol = sum(r.get("CE_VOL", 0) + r.get("PE_VOL", 0) for r in rows.values())
        return {"expiry": nearest, "rows": rows, "total_vol": total_vol}

    def chain(self) -> Optional[dict]:
        if self.cache and time.time() - self.cache_at < 45:
            return self.cache
        if self.failures >= 5 and time.time() - self.last_fail < 600:
            return None  # back off for 10 minutes after repeated failures
        try:
            parsed = None
            try:
                info = self._get("/api/option-chain-contract-info", {"symbol": "NIFTY"})
                expiries = info.get("expiryDates") or []
                if expiries:
                    data = self._get("/api/option-chain-v3",
                                     {"type": "Indices", "symbol": "NIFTY", "expiry": expiries[0]})
                    parsed = self._parse(data)
                    if parsed and not parsed["expiry"]:
                        parsed["expiry"] = expiries[0]
            except Exception:  # noqa: BLE001 - fall back to the older endpoint
                parsed = None
            if not parsed:
                parsed = self._parse(self._get("/api/option-chain-indices", {"symbol": "NIFTY"}))
            if not parsed:
                raise ValueError("empty option chain")
            self.cache, self.cache_at, self.failures = parsed, time.time(), 0
            return parsed
        except Exception as exc:  # noqa: BLE001
            self.failures += 1
            self.last_fail = time.time()
            log.info("NSE option chain unavailable (%s)", exc)
            return None

    def premium(self, strike: int, side: str) -> Optional[float]:
        ch = self.chain()
        if not ch:
            return None
        return ch["rows"].get(int(strike), {}).get(side)

    def expiry(self) -> Optional[str]:
        ch = self.chain()
        return ch["expiry"] if ch else None

    def fii_dii(self) -> Optional[dict]:
        """Previous session's FII and DII net cash flows in ₹ crore (best effort)."""
        try:
            out: dict = {}
            for row in self._get("/api/fiidiiTradeReact", {}) or []:
                cat = str(row.get("category", "")).upper()
                net = float(str(row.get("netValue", "0")).replace(",", ""))
                if cat.startswith("FII"):
                    out["fii"], out["date"] = net, row.get("date", "")
                elif cat.startswith("DII"):
                    out["dii"] = net
            return out if "fii" in out else None
        except Exception as exc:  # noqa: BLE001
            log.info("FII/DII data unavailable (%s)", exc)
            return None


class MorningBias:
    """Reads today's direction from bias.json, written each morning by the news brief.

    bias.json looks like {"date": "2026-12-09", "allow": "CALL", "note": "short reason"}
    where allow is CALL, PUT, BOTH or NONE (skip the day). Missing or stale file = BOTH.
    """

    def __init__(self, url: str):
        self.url = url
        self.data: Optional[dict] = None
        self.fetched_at = 0.0

    def get(self, today: date) -> dict:
        if self.url and time.time() - self.fetched_at > 240:
            try:
                r = requests.get(self.url, params={"t": int(time.time())}, timeout=10,
                                 headers={"Cache-Control": "no-cache"})
                if r.ok:
                    self.data = r.json()
                self.fetched_at = time.time()
            except Exception as exc:  # noqa: BLE001 - keep the last good value
                log.info("Morning brief unavailable (%s)", exc)
                self.fetched_at = time.time()
        d = self.data or {}
        if d.get("date") != today.isoformat():
            return {"allow": "BOTH", "note": "", "source": "none"}
        allow = str(d.get("allow", "BOTH")).upper()
        if allow not in ("CALL", "PUT", "BOTH", "NONE"):
            allow = "BOTH"
        return {"allow": allow, "note": str(d.get("note", ""))[:200], "source": "brief"}


def bias_url_default() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY")  # set automatically inside GitHub Actions
    return f"https://raw.githubusercontent.com/{repo}/main/bias.json" if repo else ""


BIAS_TEXT = {"CALL": "CALLS only", "PUT": "PUTS only", "BOTH": "calls or puts (the chart decides)",
             "NONE": "skip today"}
VERDICT = {"CALL": "CALLS ONLY", "PUT": "PUTS ONLY", "BOTH": "CALLS OR PUTS", "NONE": "SKIP TODAY"}
ICON = {1: "🟢", -1: "🔴", 0: "⚪", None: "❔"}


def combine_allow(a: str, b: str) -> str:
    """Both sources must agree: NONE wins, BOTH defers to the other, CALL vs PUT is a conflict."""
    if "NONE" in (a, b):
        return "NONE"
    if a == "BOTH":
        return b
    if b == "BOTH":
        return a
    return a if a == b else "NONE"


class MarketContext:
    """The bot's own pre-market check, done once a day after the first 5-minute candle.

    Looks at US and Asian markets, crude oil, India VIX, FII/DII flows, yesterday's Nifty candle,
    today's gap, the option chain (PCR and OI walls) and the event calendar in events.json,
    then allows CALL, PUT, BOTH or NONE (skip the day).
    """

    US = {"S&P 500": "^GSPC", "Nasdaq": "^IXIC"}
    ASIA = {"Nikkei": "^N225", "Hang Seng": "^HSI", "Kospi": "^KS11"}
    CRUDE = "BZ=F"

    def __init__(self, nse: Optional["NSEOptions"], events_path: Path, yf_module=None):
        self.nse = nse
        self.events_path = events_path
        self._yf = yf_module
        self.day: Optional[date] = None
        self.result: Optional[dict] = None
        self.tries = 0

    @property
    def yf(self):
        if self._yf is None:
            import yfinance as yf
            self._yf = yf
        return self._yf

    def get(self, now: datetime, c5: pd.DataFrame) -> Optional[dict]:
        if self.day != now.date():
            self.day, self.result, self.tries = now.date(), None, 0
        if self.result is not None or self.tries >= 3:
            return self.result
        if rows_on(c5, now.date()).empty:
            return None  # wait for the first 5-minute candle so today's gap is known
        self.tries += 1
        try:
            self.result = self.evaluate(now, c5)
        except Exception:  # noqa: BLE001
            log.exception("Market check failed")
        return self.result

    # ---- data helpers (each returns None when data is missing)
    def _closes(self, symbol: str) -> pd.Series:
        df = self.yf.Ticker(symbol).history(period="10d", interval="1d", auto_adjust=False, timeout=15)
        if df is None or df.empty:
            return pd.Series(dtype=float)
        return df["Close"].dropna()

    def _change(self, symbol: str, must_be_on: Optional[date] = None) -> Optional[float]:
        try:
            c = self._closes(symbol)
            if len(c) < 2 or (must_be_on and c.index[-1].date() != must_be_on):
                return None
            return float((c.iloc[-1] / c.iloc[-2] - 1) * 100)
        except Exception as exc:  # noqa: BLE001
            log.info("No data for %s (%s)", symbol, exc)
            return None

    def _vix_yesterday(self, today: date) -> Optional[float]:
        try:
            c = self._closes("^INDIAVIX")
            c = c[[i.date() < today for i in c.index]]
            return float((c.iloc[-1] / c.iloc[-2] - 1) * 100) if len(c) >= 2 else None
        except Exception:  # noqa: BLE001
            return None

    def _events(self, today: date) -> list:
        try:
            items = json.loads(self.events_path.read_text(encoding="utf-8"))
            return [e for e in items if e.get("date") == today.isoformat()]
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _vote(x: Optional[float], up: float, down: float) -> Optional[int]:
        if x is None:
            return None
        return 1 if x >= up else -1 if x <= down else 0

    # ---- the check itself
    def evaluate(self, now: datetime, c5: pd.DataFrame) -> dict:
        today = now.date()
        pc = lambda x: "n/a" if x is None else f"{x:+.1f}%"  # noqa: E731
        avg = lambda xs: (sum(xs) / len(xs)) if xs else None  # noqa: E731
        f: list[tuple[Optional[int], str]] = []

        us = {k: self._change(sym) for k, sym in self.US.items()}
        f.append((self._vote(avg([x for x in us.values() if x is not None]), 0.5, -0.5),
                  "US last night: " + ", ".join(f"{k} {pc(x)}" for k, x in us.items())))

        asia = {k: self._change(sym, must_be_on=today) for k, sym in self.ASIA.items()}
        f.append((self._vote(avg([x for x in asia.values() if x is not None]), 0.5, -0.5),
                  "Asia today: " + ", ".join(f"{k} {pc(x)}" for k, x in asia.items())))

        crude = self._change(self.CRUDE)
        f.append((self._vote(None if crude is None else -crude, 2, -2), f"Brent crude {pc(crude)}"))

        vix_y = self._vix_yesterday(today)
        f.append((self._vote(None if vix_y is None else -vix_y, 5, -5), f"India VIX yesterday {pc(vix_y)}"))

        flows = self.nse.fii_dii() if self.nse else None
        if flows:
            dii = f", DII {flows.get('dii', 0):+,.0f} cr" if "dii" in flows else ""
            f.append((self._vote(flows["fii"], 1000, -1000),
                      f"FII {flows['fii']:+,.0f} cr{dii} ({flows.get('date', '')})"))
        else:
            f.append((None, "FII/DII: n/a"))

        prev = c5[[i.date() < today for i in c5.index]]
        days = sorted({i.date() for i in prev.index})
        yc = None
        if days:
            y = prev[[i.date() == days[-1] for i in prev.index]]
            yh, yl, yc = float(y["High"].max()), float(y["Low"].min()), float(y["Close"].iloc[-1])
            pos = (yc - yl) / (yh - yl) if yh > yl else 0.5
            ref_day = days[-4] if len(days) >= 4 else days[0]
            ref = prev[[i.date() == ref_day for i in prev.index]]
            c_ref = float(ref["Close"].iloc[-1])
            where = "near its high" if pos >= 0.7 else "near its low" if pos <= 0.3 else "mid-range"
            trend = "up" if yc > c_ref else "down"
            vote = 1 if (pos >= 0.7 and yc > c_ref) else -1 if (pos <= 0.3 and yc < c_ref) else 0
            f.append((vote, f"Yesterday: closed {where} at {yc:,.0f}, 3-day trend {trend}"))
        else:
            f.append((None, "Yesterday's candle: n/a"))

        todays = rows_on(c5, today)
        gap = None
        if yc and not todays.empty:
            gap = (float(todays["Open"].iloc[0]) / yc - 1) * 100
        f.append((self._vote(gap, 0.25, -0.25), f"Gap at open {'n/a' if gap is None else f'{gap:+.2f}%'}"))

        chain = self.nse.chain() if self.nse else None
        if chain:
            rows = chain["rows"]
            ce = sum(r.get("CE_OI", 0) for r in rows.values())
            pe = sum(r.get("PE_OI", 0) for r in rows.values())
            pcr = pe / ce if ce else None
            spot = float(todays["Close"].iloc[-1]) if not todays.empty else yc
            above = {k: r for k, r in rows.items() if spot is None or k >= spot} or rows
            below = {k: r for k, r in rows.items() if spot is None or k <= spot} or rows
            res = max(above, key=lambda k: above[k].get("CE_OI", 0))   # biggest call wall above price
            sup = max(below, key=lambda k: below[k].get("PE_OI", 0))   # biggest put wall below price
            f.append((self._vote(pcr, 1.2, 0.8),
                      f"PCR {'n/a' if pcr is None else f'{pcr:.2f}'} | OI resistance {res:,} / support {sup:,}"))
        else:
            f.append((None, "Option chain: n/a"))

        events = self._events(today)
        exp = self.nse.expiry() if self.nse else None
        is_expiry = (exp.lower() == now.strftime("%d-%b-%Y").lower()) if exp else now.weekday() == 1

        bull = sum(1 for v, _ in f if v == 1)
        bear = sum(1 for v, _ in f if v == -1)
        score = bull - bear
        reasons = [f"event: {e.get('event', '?')}" for e in events if str(e.get("action", "")).upper() == "SKIP"]
        if gap is not None and abs(gap) >= 1.0:
            reasons.append(f"gap {gap:+.2f}% is too big")
        if vix_y is not None and vix_y >= 8:
            reasons.append(f"VIX jumped {vix_y:+.1f}% yesterday")
        if bull >= 3 and bear >= 3:
            reasons.append(f"signals conflict ({bull} up vs {bear} down)")
        if reasons:
            allow = "NONE"
        elif score >= 2 and bear <= 1:
            allow = "CALL"
        elif score <= -2 and bull <= 1:
            allow = "PUT"
        else:
            allow = "BOTH"
        if allow == "BOTH" and is_expiry:
            allow = "NONE"
            reasons.append("expiry day without a clear direction")

        lines = [f"🧭 Market check, {now:%a %d %b} ({now:%H:%M})", f"Today: {VERDICT[allow]}"]
        lines += [f"{ICON[v]} {t}" for v, t in f]
        if events:
            lines.append("📅 " + "; ".join(str(e.get("event", "")) for e in events))
        lines.append(f"Score {score:+d} ({bull} 🟢 vs {bear} 🔴)")
        if reasons:
            lines.append("⛔ Skip because: " + "; ".join(reasons))
        elif allow == "BOTH":
            lines.append("No clear tilt: both directions allowed, the chart decides.")
        else:
            lines.append(f"I'll only send ENTER for {BIAS_TEXT[allow]}.")
        note = "; ".join(reasons) if reasons else f"market check score {score:+d}"
        return {"allow": allow, "note": note[:200], "message": "\n".join(lines), "score": score}


# ================================================================ helpers
def next_tuesday(now: datetime) -> date:
    """Nifty weekly options expire on Tuesday (holiday shifts not handled here)."""
    days = (1 - now.weekday()) % 7
    if days == 0 and now.time() > dtime(15, 30):
        days = 7
    return now.date() + timedelta(days=days)


def pct(last: Optional[float], prev: Optional[float]) -> Optional[float]:
    if last is None or prev in (None, 0):
        return None
    return (last / prev - 1) * 100


def fmt_vix(last: Optional[float], chg: Optional[float]) -> str:
    if last is None:
        return "VIX n/a"
    return f"VIX {last:.2f}" + (f" ({chg:+.1f}%)" if chg is not None else "")


def money(x: Optional[float]) -> str:
    return "check Groww" if x is None else f"₹{x:.2f}"


def tick_up(x: float) -> float:
    """Round up to NSE's ₹0.05 option tick (keeps the loss at or under the risk, the gain at or over the target)."""
    return math.ceil(x * 20 - 1e-6) / 20


def short_exp(exp: str) -> str:
    """'15-Dec-2026' -> '15 Dec'."""
    try:
        return datetime.strptime(exp, "%d-%b-%Y").strftime("%d %b")
    except (TypeError, ValueError):
        return str(exp)


def groww_option(exp: str, strike: int, opt: str) -> str:
    """Links to the exact option on Groww, plus the chain as a backup.
    Groww uses NSE symbols: monthly expiry NIFTY26DEC23100CE, weekly NIFTY26N1723100CE (month code 1-9, O, N, D)."""
    try:
        d = datetime.strptime(exp, "%d-%b-%Y").date()
    except (TypeError, ValueError):
        return groww_chain(exp)
    monthly = (d + timedelta(days=7)).month != d.month          # last expiry of the month
    code = d.strftime("%b").upper() if monthly else ("123456789OND"[d.month - 1] + f"{d.day:02d}")
    sym = f"NIFTY{d:%y}{code}{int(strike)}{opt}"
    return (f"📲 Open this option in Groww: https://groww.in/options/nifty/{sym}\n"
            f"(if that page doesn't open: https://groww.in/options/nifty?expiry={d:%Y-%m-%d})")


def groww_chain(exp: str) -> str:
    """Link to the Nifty option chain for this expiry on Groww (opens the app if it handles groww.in links)."""
    try:
        d = datetime.strptime(exp, "%d-%b-%Y").date()
        return f"📲 Open in Groww: https://groww.in/options/nifty?expiry={d:%Y-%m-%d}"
    except (TypeError, ValueError):
        return "📲 Open in Groww: https://groww.in/options/nifty"


def rupees(x: float) -> str:
    return f"{'+' if x >= 0 else '−'}₹{abs(x):,.0f}"


def gap_text(points: float) -> str:
    return "right at" if points < 1 else f"{points:.0f} pts from"


# ================================================================ engine
@dataclass
class DayState:
    day: str
    or_high: Optional[float] = None
    or_low: Optional[float] = None
    mid_high: Optional[float] = None
    mid_low: Optional[float] = None
    sent: list = field(default_factory=list)   # one-time message keys
    last_eval: Optional[str] = None            # last closed candle evaluated
    entered: bool = False
    done: bool = False
    trade: Optional[dict] = None
    seen_data: bool = False    # today's candles have arrived at least once
    skip_day: bool = False     # the market check said skip: no BUY signals, shadows only
    shadows: list = field(default_factory=list)  # breakouts a filter blocked, tracked silently
    day_outcome: str = ""
    day_note: str = ""
    closed: bool = False       # everything resolved, summary sent
    trades: list = field(default_factory=list)  # finished trades earlier today (a morning win)
    bonus: bool = False        # morning target hit: watching for one LOW-risk afternoon trade


class Engine:
    def __init__(self, cfg: Config, notifier: Notifier, nse: Optional[NSEOptions],
                 state_dir: Path, persist: bool = True, bias: Optional[MorningBias] = None,
                 results_path: Optional[Path] = None, context: Optional[MarketContext] = None):
        self.cfg = cfg
        self.context = context
        self.results_path = results_path
        self.mem_rows: list[dict] = []  # used when there is no results file
        self.n = notifier
        self.nse = nse
        self.state_dir = state_dir
        self.persist = persist
        self.bias = bias
        self.st: Optional[DayState] = None
        self.vol_samples: list[tuple[datetime, float]] = []  # (time, cumulative option volume today)
        self.rv_source = self._rv20_yahoo   # 20-day realised volatility (tests can replace it)
        self._rv_cache: tuple = (None, None)

    def _bias(self, now: datetime, c5: pd.DataFrame) -> dict:
        """Today's allowed direction: the bot's market check combined with Claude's brief (if any)."""
        parts = []
        if self.context:
            r = self.context.get(now, c5)
            if r:
                parts.append(("market check", r["allow"], r["note"]))
        if self.bias:
            b = self.bias.get(now.date())
            if b["source"] == "brief":
                parts.append(("morning brief", b["allow"], b["note"]))
        if not parts:
            return {"allow": "BOTH", "note": "", "source": "none"}
        allow = "BOTH"
        for _, a, _ in parts:
            allow = combine_allow(allow, a)
        return {"allow": allow, "note": "; ".join(n for _, _, n in parts if n),
                "source": " + ".join(name for name, _, _ in parts)}

    def _sample_volume(self, now: datetime) -> None:
        """Record today's cumulative Nifty option volume (nearest expiry, all strikes) once a minute."""
        if not self.nse or not hasattr(self.nse, "chain"):
            return
        try:
            ch = self.nse.chain()
        except Exception:  # noqa: BLE001
            return
        total = (ch or {}).get("total_vol")
        if not total:
            return
        self.vol_samples = [(t, v) for t, v in self.vol_samples if t.date() == now.date()]
        if not self.vol_samples or total >= self.vol_samples[-1][1]:
            self.vol_samples.append((now, float(total)))

    def _vol_ratio(self, now: datetime) -> Optional[float]:
        """Option volume in the last 5 minutes vs the average 5 minutes earlier today (1.0 = normal)."""
        s = [(t, v) for t, v in self.vol_samples if t.date() == now.date()]
        if len(s) < 10:
            return None
        cut = now - timedelta(minutes=5)
        before = [v for t, v in s if t <= cut]
        if not before:
            return None
        recent = s[-1][1] - before[-1]
        span = (cut - s[0][0]).total_seconds() / 60
        if span < 10:
            return None
        base = (before[-1] - s[0][1]) / span * 5
        return round(recent / base, 2) if base > 0 else None

    def _risk(self, now, side, bias, vol_ratio, vix_chg, exp_day, width, past, prem) -> tuple[str, list]:
        """Simple risk rating for a signal: counts warning signs (heuristic, checked by the scorecard)."""
        reasons, points = [], 0
        if bias["source"] == "none":
            points += 1; reasons.append("no market check today")
        elif bias["allow"] == "BOTH":
            points += 1; reasons.append("mixed-direction day")
        if vol_ratio is not None and vol_ratio < 1.0:
            points += 1; reasons.append(f"low volume ({vol_ratio:.1f}× normal)")
        elif vol_ratio is not None and vol_ratio >= 1.5:
            points -= 1
        if vix_chg is not None and abs(vix_chg) >= 3:
            points += 1; reasons.append(f"VIX moving fast ({vix_chg:+.1f}%)")
        if exp_day:
            points += 1; reasons.append("expiry day (fast premium decay)")
        if now.time() >= PM_START:
            points += 1; reasons.append("afternoon entry (less time to work)")
        if width > 140:
            points += 1; reasons.append(f"wide range ({width:.0f} pts, volatile)")
        elif width < 40:
            points += 1; reasons.append(f"narrow range ({width:.0f} pts, choppy)")
        if past > 20:
            points += 1; reasons.append(f"entry {past:.0f} pts past the breakout")
        if not prem:
            points += 1; reasons.append("no live premium")
        elif self.cfg.sl_pts / prem < 0.045:
            points += 1; reasons.append(f"tight SL ({100 * self.cfg.sl_pts / prem:.1f}% of premium, noise can hit it)")
        points = max(points, 0)
        level = "LOW" if points <= 1 else "MEDIUM" if points <= 3 else "HIGH"
        return level, reasons

    @staticmethod
    def _allowed(bias: dict, side: str) -> bool:
        return bias["allow"] in ("BOTH", side)

    # ---------- state
    def _path(self, day: date) -> Path:
        return self.state_dir / f"state_{day.isoformat()}.json"

    def state_for(self, day: date) -> DayState:
        if self.st and self.st.day == day.isoformat():
            return self.st
        p = self._path(day)
        if self.persist and p.exists():
            self.st = DayState(**json.loads(p.read_text()))
        else:
            self.st = DayState(day=day.isoformat())
        return self.st

    def save(self) -> None:
        if self.persist and self.st:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self._path(date.fromisoformat(self.st.day)).write_text(json.dumps(asdict(self.st), indent=1))

    def once(self, key: str, text: str) -> bool:
        if key in self.st.sent:
            return False
        self.st.sent.append(key)
        self.n.send(text)
        return True

    # ---------- premium helpers
    def _premium(self, strike: int, opt: str) -> Optional[float]:
        if not self.nse:
            return None
        try:
            return self.nse.premium(strike, opt)
        except Exception:  # noqa: BLE001
            return None

    def _expiry(self, now: datetime) -> tuple[str, bool]:
        exp = self.nse.expiry() if self.nse else None
        if not exp:
            exp = next_tuesday(now).strftime("%d-%b-%Y")
        is_expiry_day = exp.lower() == now.strftime("%d-%b-%Y").lower()
        return exp, is_expiry_day

    def _strike(self, spot: float, side: str, expiry_day: bool) -> int:
        step = self.cfg.step
        atm = int(round(spot / step) * step)
        if self.cfg.strike_mode == "ITM1" or expiry_day:
            return atm - step if side == "CALL" else atm + step
        return atm

    # ---------- main step (called once a minute)
    def step(self, now: datetime, c5: pd.DataFrame, ltp: Optional[float],
             vix_last: Optional[float], vix_prev: Optional[float]) -> None:
        st = self.state_for(now.date())
        if st.closed:
            return
        t = now.time()
        today = rows_on(c5, now.date())
        self._sample_volume(now)

        if today.empty and st.seen_data:
            log.warning("No candles for today in this fetch (data glitch); skipping this minute")
            return
        if not today.empty:
            st.seen_data = True
        if today.empty:
            if t >= HOLIDAY_CHECK:
                self.once("HOLIDAY", "📅 No Nifty data for today. Market holiday or a data problem. "
                                     "I'll keep checking until 10:15 AM.")
                if t >= dtime(10, 15):
                    self._finish_day(st, now, "HOLIDAY", "no market data (holiday?)")
            self.save()
            return
        if ltp is None:
            ltp = float(today["Close"].iloc[-1])

        ema = c5["Close"].ewm(span=self.cfg.ema_period, adjust=False).mean()
        last_idx = today.index[-1]
        last_close = float(today["Close"].iloc[-1])
        last_ema = float(ema.loc[last_idx])
        vix_chg = pct(vix_last, vix_prev)

        if self.cfg.strategy == "FIRST15":
            self._step_first15(st, now, today, ema, ltp, last_idx, last_close)
            self.save()
            return

        self._build_ranges(st, t, today, last_close, last_ema, vix_last, vix_chg)
        self._manage_shadows(st, now, ltp, last_idx, last_close)

        if st.done:  # real trading is over; only silent tracking is left
            self._try_close(st, now)
            self.save()
            return
        if st.trade:
            self._manage(st, now, ltp, last_idx, last_close)
            self.save()
            return
        if st.entered:
            self.save()
            return

        # today's allowed direction: the bot's own market check (+ Claude's brief if it arrives)
        bias = self._bias(now, c5)
        if self.context and self.context.result:
            self.once("CONTEXT", self.context.result["message"])
        if self.bias:
            b = self.bias.get(now.date())
            if b["source"] == "brief":
                self.once(f"BRIEF_{b['allow']}", f"📰 Claude's morning brief: {BIAS_TEXT[b['allow']]}."
                          + (f"\nWhy: {b['note']}" if b["note"] else ""))
        if bias["source"] != "none" and bias["allow"] == "NONE" and not st.skip_day:
            self.once("BIAS_NONE", f"⛔ SKIP TODAY ({bias['source']}).\nWhy: {bias['note']}\n"
                                   f"No BUY signals today. Done for today.")
            st.skip_day, st.day_note = True, bias["note"][:120]

        # end-of-window messages
        if t >= AM_END and not st.skip_day and not st.trades:
            self.once("END_AM", "🕦 11:30: no clean setup this morning. "
                                "Next: I build the midday range and watch again from 1:00 PM.")
        if t >= PM_END and st.trades:   # second-trade watch is over, the morning win stands
            self.once("END_BONUS", "🕝 2:30 PM: no LOW-risk second setup. Done for today with the "
                                   "morning win ✅")
            self._finish_day(st, now, st.trades[-1]["outcome"], "")
            self.save()
            return
        if t >= PM_END:
            if st.skip_day:
                self._finish_day(st, now, "SKIP", st.day_note)
            else:
                self.once("END_PM", "🛑 2:30 PM: no trade today. That's fine: no trade is a good trade "
                                    "when the setup isn't there. Done for today.")
                self._finish_day(st, now, "NO_TRADE", "no clean setup")
            self.save()
            return

        window, hi, lo = None, None, None
        if AM_START <= t < AM_END and st.or_high is not None:
            window, hi, lo = "AM", st.or_high, st.or_low
        elif PM_START <= t < PM_END and st.mid_high is not None:
            window, hi, lo = "PM", st.mid_high, st.mid_low
        if st.bonus and window == "AM":
            window = None   # the second trade may only come from the afternoon window
        if window is None:
            self.save()
            return

        label = "opening range" if window == "AM" else "midday range"
        width = hi - lo
        range_block = None
        if width < self.cfg.min_range or width > self.cfg.max_range:
            narrow = width < self.cfg.min_range
            range_block = "range too narrow" if narrow else "range too wide"
            why = "too narrow (choppy)" if narrow else "too wide (too volatile)"
            if not st.skip_day:
                self.once(f"SKIP_{window}",
                          f"⏸ The {label} is {width:.0f} pts, {why}. No trade in this window.")
        silent = st.skip_day or range_block is not None   # breakouts become shadow trades only

        up, dn = hi + self.cfg.buffer, lo - self.cfg.buffer
        vix_ok_call = vix_chg is None or vix_chg <= self.cfg.vix_max_rise_call
        vix_ok_put = vix_chg is None or vix_chg >= -self.cfg.vix_max_fall_put
        call_ok = last_close > last_ema and vix_ok_call and self._allowed(bias, "CALL")
        put_ok = last_close < last_ema and vix_ok_put and self._allowed(bias, "PUT")

        # GET READY (checked every minute on the latest price)
        exp, exp_day = self._expiry(now)
        if not silent and call_ok and up - self.cfg.ready_dist <= ltp < up:
            k = self._strike(up, "CALL", exp_day)
            p = self._premium(k, "CE")
            self.once(f"READY_{window}_CALL",
                      f"⚠️ GET READY: BUY NIFTY {k} CE ({short_exp(exp)})\n"
                      f"Only if a 5-min candle closes above {up:,.0f} (Nifty now {ltp:,.0f}).\n"
                      + (f"Premium now ≈ ₹{p:.2f}. " if p else "")
                      + "Keep the Groww order ready. Don't buy yet."
                      + ("\n(2nd trade: I'll only send BUY if it's 🟢 LOW risk.)" if st.bonus else ""))
        if not silent and put_ok and dn < ltp <= dn + self.cfg.ready_dist:
            k = self._strike(dn, "PUT", exp_day)
            p = self._premium(k, "PE")
            self.once(f"READY_{window}_PUT",
                      f"⚠️ GET READY: BUY NIFTY {k} PE ({short_exp(exp)})\n"
                      f"Only if a 5-min candle closes below {dn:,.0f} (Nifty now {ltp:,.0f}).\n"
                      + (f"Premium now ≈ ₹{p:.2f}. " if p else "")
                      + "Keep the Groww order ready. Don't buy yet."
                      + ("\n(2nd trade: I'll only send BUY if it's 🟢 LOW risk.)" if st.bonus else ""))

        # ENTER NOW (checked once per newly closed 5-min candle inside the window)
        key = last_idx.isoformat()
        w_start = AM_START if window == "AM" else PM_START
        if key != st.last_eval and last_idx.time() >= w_start:
            st.last_eval = key
            side = "CALL" if last_close >= up else "PUT" if last_close <= dn else None
            if side and silent:
                self._shadow(st, now, side, window, "skip day" if st.skip_day else range_block,
                             ltp, hi if side == "CALL" else lo, last_idx)
            elif side:
                self._try_enter(st, now, side, window, label, hi, lo, last_close, ltp, last_ema,
                                call_ok if side == "CALL" else put_ok, vix_last, vix_chg, last_idx, bias)
        self.save()

    # ---------- FIRST15 risk: market volatility was the only factor that held up in the 2017-2026 backtest
    @staticmethod
    def _rv20_yahoo(today: date) -> Optional[float]:
        import yfinance as yf
        df = yf.Ticker(YahooSource.NIFTY).history(period="3mo", interval="1d", auto_adjust=False, timeout=15)
        c = df["Close"].dropna()
        c = c[[i.date() < today for i in c.index]]
        if len(c) < 21:
            return None
        r = np.log(c / c.shift(1)).dropna().tail(20)
        return float(r.std() * np.sqrt(252))

    def _rv20(self, today: date) -> Optional[float]:
        if self._rv_cache[0] != today:
            try:
                v = self.rv_source(today)
            except Exception:  # noqa: BLE001
                v = None
            self._rv_cache = (today, v)
        return self._rv_cache[1]

    F15_RISK = {  # backtest 2017-2026, ₹750 target / ₹750 SL, by 20-day volatility
        "LOW": ("🟢 LOW", "71% wins, avg +₹226 a trade"),
        "MEDIUM": ("🟡 MEDIUM", "63% wins, avg +₹111 a trade"),
        "HIGH": ("🔴 HIGH", "59% wins, about breakeven after costs. Consider skipping"),
    }

    def _f15_ready(self, st, now, today, ema, ltp) -> None:
        """9:22-9:29: if Nifty is already most of the way to the 9:30 trigger, warn so the order is ready."""
        if today.empty or "F15_READY" in st.sent:
            return
        day_open = float(today["Open"].iloc[0])
        need = day_open * self.cfg.f15_pct / 100
        move = ltp - day_open
        if abs(move) < 0.6 * need:
            return
        side = "CALL" if move > 0 else "PUT"
        last_c, last_e = float(today["Close"].iloc[-1]), float(ema.loc[today.index[-1]])
        if (side == "CALL" and last_c <= last_e) or (side == "PUT" and last_c >= last_e):
            return   # the trend line disagrees, so 9:30 would be "no trade" anyway
        if self.cfg.f15_sides in ("CALL", "PUT") and side != self.cfg.f15_sides:
            return   # this direction is switched off, so 9:30 would be "no trade" anyway
        opt = "CE" if side == "CALL" else "PE"
        exp, exp_day = self._expiry(now)
        strike = self._strike(ltp, side, exp_day)
        self.once("F15_READY",
                  f"⚡ GET READY: Nifty is {move:+.0f} pts since the open (needs {need:.0f}+ at 9:30).\n"
                  f"If it holds, I'll send BUY NIFTY {strike} {opt} ({short_exp(exp)}) at 9:30.\n"
                  f"Open Groww and load this option now. Don't buy yet.\n{groww_option(exp, strike, opt)}")

    # ---------- FIRST15: follow a strong first 15 minutes (9:15-9:30), SL only, exit 2:45
    def _step_first15(self, st, now, today, ema, ltp, last_idx, last_close) -> None:
        if st.done:
            self._try_close(st, now)
            return
        if st.trade:
            self._manage(st, now, ltp, last_idx, last_close)
            return
        if st.entered:
            return
        if F15_READY_FROM <= now.time() < F15_DECIDE:
            self._f15_ready(st, now, today, ema, ltp)
            return
        if now.time() < F15_DECIDE:
            return
        first = rows_between(today, OR_START, F15_DECIDE)
        last_entry = dtime(*map(int, self.cfg.f15_last_entry.split(":")))
        if len(first) < 3:
            if now.time() >= last_entry:
                self.once("F15_NODATA", "⚠️ No clean data for the first 15 minutes. No trade today.")
                self._finish_day(st, now, "NO_TRADE", "first 15 min data missing")
            return
        y_open = float(first["Open"].iloc[0])
        nse_open = self.nse.index_open() if self.nse and hasattr(self.nse, "index_open") else None
        day_open = nse_open if nse_open and abs(nse_open / y_open - 1) < 0.01 else y_open
        c15 = float(first["Close"].iloc[-1])
        move = c15 - day_open
        need = day_open * self.cfg.f15_pct / 100
        if abs(move) < need:
            self.once("F15_SMALL", f"⏸ 9:30: Nifty moved {move:+.0f} pts in the first 15 minutes "
                                   f"(needs {need:.0f}+ either way, {self.cfg.f15_pct:g}%). No trade today. "
                                   f"Done for today.")
            self._finish_day(st, now, "NO_TRADE", f"first 15 min {move:+.0f} pts")
            return
        side = "CALL" if move > 0 else "PUT"
        e = float(ema.loc[first.index[-1]])
        if (side == "CALL" and c15 <= e) or (side == "PUT" and c15 >= e):
            where = "below" if side == "CALL" else "above"
            self.once("F15_TREND", f"🚫 9:30: first 15 minutes {move:+.0f} pts, but Nifty is still {where} its "
                                   f"20-EMA ({e:,.0f}). Trend doesn't agree. No trade today.")
            self._finish_day(st, now, "NO_TRADE", f"first 15 min {move:+.0f} pts, trend disagrees")
            return
        if self.cfg.f15_sides in ("CALL", "PUT") and side != self.cfg.f15_sides:
            self.once("F15_SIDE", f"⏸ 9:30: Nifty moved {move:+.0f} pts in the first 15 minutes, a {side} signal. "
                                  f"{side} trades at 9:30 lost money on real option prices (2021-26), so the bot "
                                  f"skips them. No trade today.")
            self._finish_day(st, now, "NO_TRADE", f"first 15 min {move:+.0f} pts, {side} skipped")
            return
        if now.time() > last_entry:
            self.once("F15_LATE", f"⏰ The {side} signal came too late (after {self.cfg.f15_last_entry}). "
                                  f"No entry today.")
            self._finish_day(st, now, "NO_TRADE", "signal too late")
            return
        exp, exp_day = self._expiry(now)
        opt = "CE" if side == "CALL" else "PE"
        strike = self._strike(ltp, side, exp_day)
        prem = self._premium(strike, opt)
        rv = self._rv20(now.date())
        level = None if rv is None else ("LOW" if rv < 0.12 else "MEDIUM" if rv < 0.18 else "HIGH")
        sl_rs, tgt_rs = self.cfg.f15_sl, self.cfg.f15_target
        sl = tick_up(prem - sl_rs / self.cfg.lot) if prem else None
        tgt = tick_up(prem + tgt_rs / self.cfg.lot) if (prem and tgt_rs) else None
        st.entered = True
        st.trade = {
            "side": side, "opt": opt, "strike": strike, "expiry": exp, "level": c15,
            "entry_spot": ltp, "entry_prem": prem, "sl_prem": sl, "tgt_prem": tgt, "no_target": not tgt_rs,
            "sl_rs": sl_rs, "tgt_rs": tgt_rs, "mode": "F15", "window": "F15",
            "candle": last_idx.isoformat(), "entry_time": now.strftime("%H:%M"),
            "brief": "-", "vol_ratio": None, "risk": level or "", "variants": {},
            "note": f"first 15 min {move:+.0f} pts",
        }
        name = f"NIFTY {strike} {opt}"
        if prem:
            prices = f"Buy at: ₹{prem:.2f}\nStop-loss: ₹{sl:.2f} (−₹{sl_rs:.0f})\n"
            prices += f"Target: ₹{tgt:.2f} (+₹{tgt_rs:.0f})\n" if tgt_rs else "Target: none, hold until 2:45 PM.\n"
        else:
            prices = (f"Buy at: market price in Groww\n"
                      f"Stop-loss: buy price − ₹{sl_rs / self.cfg.lot:.2f} (−₹{sl_rs:.0f})\n")
            prices += (f"Target: buy price + ₹{tgt_rs / self.cfg.lot:.2f} (+₹{tgt_rs:.0f})\n" if tgt_rs
                       else "Target: none, hold until 2:45 PM.\n")
        groww = (f"In Groww: set Safe Exit right after buying (+₹{tgt_rs:.0f} / −₹{sl_rs:.0f}). Exit by 2:45 PM."
                 if tgt_rs else "In Groww: place a stop-loss SELL right after buying. Exit by 2:45 PM.")
        word = "up" if side == "CALL" else "down"
        if level:
            icon, past = self.F15_RISK[level]
            risk_line = f"Risk: {icon} (market volatility {rv * 100:.0f}%). Past results at this level: {past}.\n"
        else:
            risk_line = "Risk: not available today (no volatility data).\n"
        self.n.send(
            f"✅ BUY {name} ({short_exp(exp)}), 1 lot ({self.cfg.lot} qty)\n"
            f"{prices}"
            f"{risk_line}"
            f"{groww}\n"
            f"Why: Nifty moved {abs(move):.0f} pts {word} in the first 15 minutes and the trend agrees.\n"
            f"{groww_option(exp, strike, opt)}"
        )

    # ---------- ranges
    def _build_ranges(self, st, t, today, last_close, last_ema, vix_last, vix_chg) -> None:
        trend = "above" if last_close > last_ema else "below"
        if st.or_high is None and t >= OR_END:
            orc = rows_between(today, OR_START, OR_END)
            if len(orc) >= 5:
                st.or_high, st.or_low = float(orc["High"].max()), float(orc["Low"].min())
                self._announce(st, "AM", "Opening range (9:15-9:45)", st.or_high, st.or_low,
                               trend, last_ema, vix_last, vix_chg, "11:30 AM")
        if st.mid_high is None and t >= MID_END:
            mid = rows_between(today, MID_START, MID_END)
            if len(mid) >= 12:
                st.mid_high, st.mid_low = float(mid["High"].max()), float(mid["Low"].min())
                if not st.entered and not st.done:
                    self._announce(st, "PM", "Midday range (11:30-1:00)", st.mid_high, st.mid_low,
                                   trend, last_ema, vix_last, vix_chg, "2:30 PM")

    def _announce(self, st, window, title, hi, lo, trend, ema, vix_last, vix_chg, until) -> None:
        if st.skip_day:
            return
        b = self.cfg.buffer
        self.once(f"RANGE_{window}",
                  f"📊 {title} set\n"
                  f"High {hi:.0f} | Low {lo:.0f} | Width {hi - lo:.0f} pts\n"
                  f"CALL trigger: 5-min close above {hi + b:.0f}\n"
                  f"PUT trigger: 5-min close below {lo - b:.0f}\n"
                  f"Nifty is {trend} its 20-EMA ({ema:.0f}) | {fmt_vix(vix_last, vix_chg)}\n"
                  f"Watching until {until}. I'll warn you before any entry.")

    # ---------- entry
    def _try_enter(self, st, now, side, window, label, hi, lo, close, ltp, ema, ok,
                   vix_last, vix_chg, candle_idx, bias=None) -> None:
        bias = bias or {"allow": "BOTH", "note": "", "source": "none"}
        level = hi if side == "CALL" else lo
        past = (close - hi) if side == "CALL" else (lo - close)
        word = "above" if side == "CALL" else "below"
        if not self._allowed(bias, side):
            self.once(f"BIASBLOCK_{window}_{side}",
                      f"🚫 {side} breakout {word} the {label} at {close:.0f}, but today's {bias['source']} "
                      f"allows {BIAS_TEXT[bias['allow']]}. Not our trade. No entry.")
            self._shadow(st, now, side, window, "market check", ltp, level, candle_idx)
            return
        if past > self.cfg.max_chase:
            self.once(f"CHASE_{window}_{side}",
                      f"🏃 Nifty closed {past:.0f} pts {word} the {label} in one go ({close:.0f}). "
                      f"Too late to chase. No entry on this move.")
            self._shadow(st, now, side, window, "too late to chase", ltp, level, candle_idx)
            return
        if not ok:
            reasons = []
            if side == "CALL" and close <= ema:
                reasons.append(f"Nifty below 20-EMA {ema:.0f}")
            if side == "PUT" and close >= ema:
                reasons.append(f"Nifty above 20-EMA {ema:.0f}")
            if vix_chg is not None and side == "CALL" and vix_chg > self.cfg.vix_max_rise_call:
                reasons.append(f"VIX rising {vix_chg:+.1f}%")
            if vix_chg is not None and side == "PUT" and vix_chg < -self.cfg.vix_max_fall_put:
                reasons.append(f"VIX falling {vix_chg:+.1f}%")
            self.once(f"CONFLICT_{window}_{side}",
                      f"🚫 Breakout {word} the {label} at {close:.0f}, but signals conflict "
                      f"({', '.join(reasons) or 'filters disagree'}). No trade.")
            self._shadow(st, now, side, window, "trend/VIX", ltp, level, candle_idx)
            return

        exp, exp_day = self._expiry(now)
        opt = "CE" if side == "CALL" else "PE"
        strike = self._strike(ltp, side, exp_day)
        prem = self._premium(strike, opt)
        vol_ratio = self._vol_ratio(now)
        risk_level, risk_reasons = self._risk(now, side, bias, vol_ratio, vix_chg, exp_day, hi - lo, past, prem)
        if st.bonus and risk_level != "LOW":
            self.once(f"BONUSBLOCK_{window}_{side}",
                      f"🚫 {side} breakout {word} the {label} at {close:.0f}, but it's {risk_level} risk"
                      + (f" ({'; '.join(risk_reasons[:2])})" if risk_reasons else "")
                      + ". A second trade must be 🟢 LOW risk. No entry. Keep the morning win.")
            self._shadow(st, now, side, window, "2nd trade not LOW risk", ltp, level, candle_idx)
            return
        sl = tick_up(prem - self.cfg.sl_pts) if prem else None
        tgt = tick_up(prem + self.cfg.tgt_pts) if prem else None
        st.entered = True
        st.trade = {
            "side": side, "opt": opt, "strike": strike, "expiry": exp, "level": level,
            "entry_spot": ltp, "entry_prem": prem, "sl_prem": sl, "tgt_prem": tgt,
            "candle": candle_idx.isoformat(), "entry_time": now.strftime("%H:%M"),
            "brief": bias["allow"] if bias["source"] != "none" else "-",
            "vol_ratio": vol_ratio,
            "risk": risk_level,
            "window": window,
            "note": "2nd trade (after morning win)" if st.bonus else "",
            "variants": {str(int(x)): {"risk": x, "open": True,
                                       "sl": tick_up(prem - x / self.cfg.lot) if prem else None}
                         for x in self.cfg.sl_compare},
        }
        name = f"NIFTY {strike} {opt}"
        risk, target, sl_pts, tgt_pts = self.cfg.risk, self.cfg.target, self.cfg.sl_pts, self.cfg.tgt_pts
        if prem:
            prices = (f"Buy at: ₹{prem:.2f}\n"
                      f"SL: ₹{sl:.2f} (−₹{risk:.0f})\n"
                      f"Target: ₹{tgt:.2f} (+₹{target:.0f})")
        else:
            prices = (f"Buy at: market price in Groww\n"
                      f"SL: buy price − ₹{sl_pts:.2f} (−₹{risk:.0f})\n"
                      f"Target: buy price + ₹{tgt_pts:.2f} (+₹{target:.0f})")
        check = f" · {BIAS_TEXT[bias['allow']]} day ✅" if bias["source"] != "none" else ""
        if vol_ratio is not None:
            check += f" · volume {vol_ratio:.1f}× normal"
        risk_icon = {"LOW": "🟢 LOW", "MEDIUM": "🟡 MEDIUM", "HIGH": "🔴 HIGH"}[risk_level]
        risk_tip = {"LOW": "normal setup", "MEDIUM": "take it only if you're comfortable",
                    "HIGH": "consider skipping"}[risk_level]
        risk_line = f"Risk: {risk_icon} ({risk_tip})"
        if risk_reasons:
            risk_line += "\n  · " + "\n  · ".join(risk_reasons[:3])
        second = "2nd trade of the day (morning target already hit)\n" if st.bonus else ""
        self.n.send(
            f"✅ BUY {name} ({short_exp(exp)}), 1 lot ({self.cfg.lot} qty)\n"
            f"{second}"
            f"{prices}\n"
            f"{risk_line}\n"
            f"Exit by 2:45 PM. Use Groww Safe Exit +₹{target:.0f} / −₹{risk:.0f}.\n"
            f"Why: broke {word} the {label} ({level:,.0f}){check}"
        )

    # ---------- trade management
    # The real trade uses the ₹500 SL. For learning, each trade also tracks "what if the SL had been
    # wider" (SL_COMPARE, same ₹500 target). Those variants are silent: they only show in the summary.
    def _move(self, tr, ltp) -> float:
        return (ltp - tr["entry_spot"]) if tr["side"] == "CALL" else (tr["entry_spot"] - ltp)

    def _manage(self, st, now, ltp, last_idx, last_close) -> None:
        tr, t = st.trade, now.time()
        name = f"NIFTY {tr['strike']} {tr['opt']}"
        live = bool(tr["entry_prem"])
        prem = self._premium(tr["strike"], tr["opt"]) if live else None
        move = self._move(tr, ltp)
        main_open = not tr.get("outcome")
        delta = self.cfg.delta_est

        if t >= HARD_EXIT:
            if main_open:
                self._exit_main(st, now, ltp, prem, "TIME",
                                f"⏰ SELL {name} now: 2:45 PM exit, whatever the P&L. Done for today.")
            self._close_variants(tr, ltp, prem, "TIME")
            self._maybe_finish(st, now)
            return
        if t >= EXIT_WARN and main_open:
            self.once("EXIT_WARN", f"⏰ 2:40 PM: get ready to SELL {name} at 2:45.")

        # target (the same ₹500 target for the real trade and every SL variant)
        if tr.get("no_target"):
            hit_target = False
        elif live:
            hit_target = prem is not None and prem >= tr["tgt_prem"]
        else:
            hit_target = move >= (tr.get("tgt_rs", self.cfg.target) / self.cfg.lot) / delta
        if hit_target:
            if main_open:
                done = "Morning trade done ✅" if self._can_second(st, tr, now) else "Done for today ✅"
                tg_rs = tr.get("tgt_rs", self.cfg.target)
                text = (f"🎯 SELL {name} now: target hit (≈ ₹{prem:.2f}, +₹{tg_rs:.0f}). "
                        f"{done}") if live else (
                        f"🎯 SELL {name} now: target likely hit (Nifty {abs(move):.0f} pts your way, "
                        f"≈ +₹{tg_rs:.0f}). Check Groww. {done}")
                self._exit_main(st, now, ltp, prem, "TARGET", text)
            self._close_variants(tr, ltp, prem, "TARGET")
            self._maybe_finish(st, now)
            return

        # the real ₹500 SL
        if main_open:
            risk_rs = tr.get("sl_rs", self.cfg.risk)
            hit_sl = (prem is not None and prem <= tr["sl_prem"]) if live else \
                move <= -(risk_rs / self.cfg.lot) / delta
            if hit_sl:
                text = (f"🛑 SELL {name} now: SL hit (≈ ₹{prem:.2f}, −₹{risk_rs:.0f}). "
                        f"Done for today, no re-entry.") if live else (
                        f"🛑 SELL {name} now: SL likely hit (Nifty {abs(move):.0f} pts against you, "
                        f"≈ −₹{risk_rs:.0f}). Check Groww. Done for today, no re-entry.")
                self._exit_main(st, now, ltp, prem, "STOP", text)

        # silent what-if SLs
        for v in tr.get("variants", {}).values():
            if not v["open"]:
                continue
            hit = (prem is not None and prem <= v["sl"]) if live else move <= -(v["risk"] / self.cfg.lot) / delta
            if hit:
                v.update(open=False, outcome="STOP", pnl=-v["risk"])

        # setup failed: a 5-min close back inside the range (ORB only; FIRST15 holds to 2:45 or SL)
        key = last_idx.isoformat()
        if tr.get("mode") != "F15" and key != st.last_eval and key > tr["candle"]:
            st.last_eval = key
            broken = last_close < tr["level"] if tr["side"] == "CALL" else last_close > tr["level"]
            if broken:
                word = "below" if tr["side"] == "CALL" else "above"
                if main_open and not tr.get("outcome"):
                    self._exit_main(st, now, ltp, prem, "BROKEN",
                                    f"❌ SELL {name} now: setup failed (5-min close {last_close:,.0f} back "
                                    f"{word} {tr['level']:,.0f}). Done for today.")
                self._close_variants(tr, ltp, prem, "BROKEN")
        self._maybe_finish(st, now)

    def _pnl(self, tr, ltp, prem, outcome: str, risk: float) -> float:
        """P&L the way Groww Safe Exit books it: +target, −risk, or the current price in between."""
        if outcome == "TARGET":
            gross = tr.get("tgt_rs") or self.cfg.target
        elif outcome == "STOP":
            gross = -risk
        elif tr["entry_prem"] and prem is not None:
            gross = (prem - tr["entry_prem"]) * self.cfg.lot
        else:
            gross = self._move(tr, ltp) * self.cfg.delta_est * self.cfg.lot
        cap = float("inf") if tr.get("no_target") else (tr.get("tgt_rs") or self.cfg.target)
        return max(-risk, min(cap, gross))

    def _exit_main(self, st, now, ltp, prem, outcome: str, text: str) -> None:
        tr = st.trade
        gross = self._pnl(tr, ltp, prem, outcome, tr.get("sl_rs", self.cfg.risk))
        tr.update({
            "exit_time": now.strftime("%H:%M"), "exit_prem": prem, "outcome": outcome,
            "pnl_gross": round(gross), "pnl_net": round(gross - self.cfg.charges),
            "estimated": not (tr["entry_prem"] and prem is not None),
        })
        self.n.send(text)

    def _close_variants(self, tr, ltp, prem, outcome: str) -> None:
        for v in tr.get("variants", {}).values():
            if v["open"]:
                v.update(open=False, outcome=outcome, pnl=round(self._pnl(tr, ltp, prem, outcome, v["risk"])))

    def _can_second(self, st, tr, now) -> bool:
        """A second trade is allowed only after a morning TARGET, once a day, before 2:30 PM."""
        return (self.cfg.second_trade and tr.get("window") == "AM" and not st.trades
                and not st.skip_day and now.time() < PM_END)

    def _maybe_finish(self, st, now) -> None:
        tr = st.trade
        if tr.get("outcome") and not any(v["open"] for v in tr.get("variants", {}).values()):
            if tr["outcome"] == "TARGET" and self._can_second(st, tr, now):
                st.trades.append(tr)
                st.trade, st.entered, st.bonus = None, False, True
                self.n.send("🎁 Morning win booked. I'll still watch 1:00-2:30 PM for ONE more trade, "
                            "but only a 🟢 LOW-risk breakout of the midday range. Never after a loss. "
                            "Stopping now with the win is also fine.")
                if st.mid_high is not None:
                    b = self.cfg.buffer
                    self.once("RANGE_PM", f"📊 Midday range (11:30-1:00)\n"
                                          f"High {st.mid_high:.0f} | Low {st.mid_low:.0f} | "
                                          f"Width {st.mid_high - st.mid_low:.0f} pts\n"
                                          f"CALL trigger: 5-min close above {st.mid_high + b:.0f}\n"
                                          f"PUT trigger: 5-min close below {st.mid_low - b:.0f}\n"
                                          f"2nd trade: 🟢 LOW risk only. Watching until 2:30 PM.")
                return
            self._finish_day(st, now, tr["outcome"], "")

    # ---------- paper-trade log and daily summary
    BASE_FIELDS = ["date", "outcome", "side", "option", "brief", "entry_time", "entry_prem",
                   "exit_time", "exit_prem", "pnl_gross", "pnl_net", "estimated", "vol_ratio", "risk", "note",
                   "session"]
    TRADE_OUTCOMES = ("TARGET", "STOP", "BROKEN", "TIME")

    @property
    def FIELDS(self) -> list[str]:  # noqa: N802 - kept for compatibility
        return self.BASE_FIELDS + [f"pnl_sl{int(x)}" for x in self.cfg.sl_compare]

    def _rows(self) -> list[dict]:
        if self.results_path and self.results_path.exists():
            with self.results_path.open(newline="", encoding="utf-8") as f:
                return list(csv.DictReader(f))
        return list(self.mem_rows)

    def _append(self, row: dict) -> None:
        self._append_day([row])

    def _append_day(self, new_rows: list) -> None:
        """Write all of today's rows at once (one per trade, or one no-trade row)."""
        rows = self._rows()
        sess = new_rows[0].get("session") or "AM"
        if any(r.get("date") == new_rows[0]["date"] and (r.get("session") or "AM") == sess for r in rows):
            return  # this session is already logged today (e.g. a second run)
        if not self.results_path:
            self.mem_rows.extend(new_rows)
            return
        header_ok = False
        if self.results_path.exists():
            with self.results_path.open(newline="", encoding="utf-8") as f:
                header_ok = next(csv.reader(f), []) == self.FIELDS
        if self.results_path.exists() and not header_ok:   # new columns: rewrite the file once
            with self.results_path.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=self.FIELDS, extrasaction="ignore")
                w.writeheader()
                for r in rows:
                    w.writerow({k: r.get(k, "") for k in self.FIELDS})
        new = not self.results_path.exists()
        with self.results_path.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=self.FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerows(new_rows)

    def _scorecard(self) -> str:
        rows = self._rows()
        trades = [r for r in rows if r.get("outcome") in self.TRADE_OUTCOMES]
        days = len({r["date"] for r in rows})
        if not trades:
            report = self._filter_report()
            return f"Scorecard: no trades yet in {days} day(s) watched." + (f"\n{report}" if report else "")
        wins = sum(1 for r in trades if float(r["pnl_net"]) > 0)
        losses = len(trades) - wins
        net = sum(float(r["pnl_net"]) for r in trades)
        rate = 100 * wins / len(trades)
        verdict = "above" if rate >= 55 else "below"
        if self.cfg.strategy == "FIRST15":
            text = f"Scorecard: {len(trades)} trade(s) in {days} day(s) | {wins} win, {losses} loss | net {rupees(net)}"
            for sess, label, bt_note in (("AM", "9:30 trades", "real prices 2024-26: avg about +₹240, 2021-23 lost"),
                                         ("PM", "3 PM trades", "real prices: lost money, switched off"),
                                         ("X2", "2 PM expiry trades", "real prices 2021-26: 7 in 10 win, avg about +₹550")):
                rs = [r for r in trades if (r.get("session") or "AM") == sess]
                if rs:
                    n_net = sum(float(r["pnl_net"]) for r in rs)
                    text += (f"\n{label}: {sum(1 for r in rs if float(r['pnl_net']) > 0)}/{len(rs)} wins, "
                             f"avg {rupees(n_net / len(rs))} ({bt_note})")
        else:
            text = (f"Scorecard: {len(trades)} trade(s) in {days} day(s) | {wins} win, {losses} loss | "
                    f"win rate {rate:.0f}% ({verdict} the ~55% needed) | net {rupees(net)}")
        if self.cfg.sl_compare:
            first = f"pnl_sl{int(self.cfg.sl_compare[0])}"
            comp = [r for r in trades if r.get(first) not in ("", None)]
            parts = []
            for x in ([self.cfg.risk] + list(self.cfg.sl_compare)) if comp else []:
                col = "pnl_gross" if x == self.cfg.risk else f"pnl_sl{int(x)}"
                vals = [float(r[col]) - self.cfg.charges for r in comp]
                won = sum(1 for v in vals if v > 0)
                parts.append(f"SL ₹{x:,.0f}: {rupees(sum(vals))} ({won}/{len(vals)} wins)")
            if parts:
                text += f"\nSL comparison ({len(comp)} trade(s)): " + " | ".join(parts)
        rated = [r for r in trades if r.get("risk") in ("LOW", "MEDIUM", "HIGH")
                 and (r.get("session") or "AM") == "AM"]
        if rated:
            parts = []
            for lv in ("LOW", "MEDIUM", "HIGH"):
                rs = [r for r in rated if r["risk"] == lv]
                if rs:
                    parts.append(f"{lv} {sum(1 for r in rs if float(r['pnl_net']) > 0)}/{len(rs)} wins")
            text += "\nRisk check: " + " | ".join(parts)
        with_vol = [r for r in trades if r.get("vol_ratio") not in ("", None)]
        if with_vol:
            strong = [r for r in with_vol if float(r["vol_ratio"]) >= 1.5]
            weak = [r for r in with_vol if float(r["vol_ratio"]) < 1.5]
            wins = lambda rs: sum(1 for r in rs if float(r["pnl_net"]) > 0)  # noqa: E731
            text += (f"\nVolume check: strong (1.5×+) {wins(strong)}/{len(strong)} wins | "
                     f"normal {wins(weak)}/{len(weak)} wins")
        seconds = [r for r in trades if str(r.get("note", "")).startswith("2nd trade")]
        if seconds:
            text += (f"\n2nd trades: {sum(1 for r in seconds if float(r['pnl_net']) > 0)}/{len(seconds)} wins, "
                     f"net {rupees(sum(float(r['pnl_net']) for r in seconds))}")
        report = self._filter_report()
        if report:
            text += "\n" + report
        return text

    # ---------- shadow trades: breakouts a filter blocked, tracked silently to judge the filter
    def _shadow(self, st, now, side, window, reason, ltp, level, candle_idx) -> None:
        key = f"{window}_{side}"
        if any(x["key"] == key for x in st.shadows):
            return
        exp, exp_day = self._expiry(now)
        opt = "CE" if side == "CALL" else "PE"
        strike = self._strike(ltp, side, exp_day)
        prem = self._premium(strike, opt)
        st.shadows.append({
            "key": key, "reason": reason, "window": window, "side": side, "opt": opt, "strike": strike,
            "expiry": exp, "level": level, "entry_spot": ltp, "entry_prem": prem,
            "tgt_prem": tick_up(prem + self.cfg.tgt_pts) if prem else None,
            "sl_prem": tick_up(prem - self.cfg.sl_pts) if prem else None,
            "candle": candle_idx.isoformat(), "entry_time": now.strftime("%H:%M"),
            "open": True, "outcome": "", "pnl": None, "estimated": not prem,
        })

    def _manage_shadows(self, st, now, ltp, last_idx, last_close) -> None:
        for x in st.shadows:
            if not x["open"]:
                continue
            live = bool(x["entry_prem"])
            prem = self._premium(x["strike"], x["opt"]) if live else None
            move = self._move(x, ltp)
            delta = self.cfg.delta_est
            outcome = None
            if now.time() >= HARD_EXIT:
                outcome = "TIME"
            elif (live and prem is not None and prem >= x["tgt_prem"]) or \
                    (not live and move >= self.cfg.tgt_pts / delta):
                outcome = "TARGET"
            elif (live and prem is not None and prem <= x["sl_prem"]) or \
                    (not live and move <= -self.cfg.sl_pts / delta):
                outcome = "STOP"
            elif last_idx.isoformat() > x["candle"] and (
                    last_close < x["level"] if x["side"] == "CALL" else last_close > x["level"]):
                outcome = "BROKEN"
            if outcome:
                x.update(open=False, outcome=outcome,
                         pnl=round(self._pnl(x, ltp, prem, outcome, self.cfg.risk)))

    def _finish_day(self, st, now, outcome: str, note: str) -> None:
        """Real trading is over for today. The summary goes out once skipped signals are resolved."""
        if not st.done:
            st.done, st.day_outcome, st.day_note = True, outcome, note
        self._try_close(st, now)

    def _try_close(self, st, now) -> None:
        if st.closed or not st.done:
            return
        if any(x["open"] for x in st.shadows) and now.time() < HARD_EXIT:
            return  # wait for skipped signals to reach target / SL / setup failed / 2:45
        for x in st.shadows:
            if x["open"]:  # no fresh price at this point: close flat
                x.update(open=False, outcome="TIME", pnl=0)
        self._write_day(st, now, st.day_outcome, st.day_note)
        st.closed = True

    def _write_day(self, st, now, outcome: str, note: str) -> None:
        if "SUMMARY" in st.sent:
            return
        done = list(st.trades) + ([st.trade] if st.trade and st.trade.get("outcome") else [])
        rows = []
        for tr in done:
            row = {k: "" for k in self.FIELDS}
            row.update({
                "date": now.date().isoformat(), "outcome": tr["outcome"], "note": tr.get("note", ""),
                "side": tr["side"], "option": f"{tr['expiry']} {tr['strike']} {tr['opt']}",
                "brief": tr.get("brief", "-"), "entry_time": tr.get("entry_time", ""),
                "entry_prem": "" if tr["entry_prem"] is None else f"{tr['entry_prem']:.2f}",
                "exit_time": tr["exit_time"],
                "exit_prem": "" if tr["exit_prem"] is None else f"{tr['exit_prem']:.2f}",
                "pnl_gross": tr["pnl_gross"], "pnl_net": tr["pnl_net"],
                "estimated": "yes" if tr["estimated"] else "no",
                "vol_ratio": "" if tr.get("vol_ratio") is None else tr["vol_ratio"],
                "risk": tr.get("risk", ""),
            })
            for key, v in tr.get("variants", {}).items():
                row[f"pnl_sl{key}"] = v.get("pnl", "")
            rows.append(row)
        if not rows:
            row = {k: "" for k in self.FIELDS}
            row.update({"date": now.date().isoformat(), "outcome": outcome, "note": note})
            rows.append(row)
        self._append_day(rows)
        day = now.strftime("%a %d %b")
        label = {"TARGET": "🎯 target", "STOP": "🛑 SL", "BROKEN": "❌ setup failed",
                 "TIME": "⏰ 2:45 exit"}
        blocks = []
        for n_, tr in enumerate(done, 1):
            est = " (estimated: no live premium)" if tr["estimated"] else ""
            if tr["estimated"]:
                prices = f"Entry at {tr.get('entry_time', '')} → exit at {tr['exit_time']}, {label[tr['outcome']]}"
            else:
                prices = (f"Entry {money(tr['entry_prem'])} at {tr.get('entry_time', '')} → exit "
                          f"{money(tr['exit_prem'])} at {tr['exit_time']}, {label[tr['outcome']]}")
            head = f"Trade {n_}: " if len(done) > 1 else "Trade: "
            b = (f"{head}BUY NIFTY {tr['strike']} {tr['opt']} ({short_exp(tr['expiry'])})\n"
                 f"{prices}\n"
                 f"Result: {rupees(tr['pnl_gross'])}, about {rupees(tr['pnl_net'])} after charges{est}")
            if tr.get("risk"):
                b += f"\nRisk at entry: {tr['risk']}"
            if tr.get("vol_ratio") is not None:
                b += f"\nVolume at entry: {tr['vol_ratio']:.1f}× normal"
            variants = tr.get("variants", {})
            if variants:
                b += "\nWhat if SL was wider: " + " | ".join(
                    f"₹{int(k):,}: {label.get(v.get('outcome'), '?').split(' ')[0]} {rupees(v.get('pnl', 0))}"
                    for k, v in variants.items())
            blocks.append(b)
        if done:
            body = "\n".join(blocks)
            if len(done) > 1:
                body += f"\nDay total: about {rupees(sum(t['pnl_net'] for t in done))} after charges"
        else:
            body = f"No trade today ({note})."
        if st.shadows:
            icon = {"TARGET": "🎯 would have won", "STOP": "🛑 would have lost", "BROKEN": "❌ would have exited",
                    "TIME": "⏰ would have exited"}
            body += "\nSkipped signals: " + " | ".join(
                f"{x['side']} ({x['reason']}) {icon.get(x['outcome'], '?')} {rupees(x['pnl'] or 0)}"
                for x in st.shadows)
            self._append_shadows(now, st.shadows)
        self.once("SUMMARY", f"📋 Paper trade summary, {day}\n{body}\n{self._scorecard()}")

    SHADOW_FIELDS = ["date", "window", "side", "reason", "option", "entry_time", "entry_prem",
                     "outcome", "pnl", "estimated"]

    def _shadow_path(self) -> Optional[Path]:
        return self.results_path.with_name("shadows.csv") if self.results_path else None

    def _shadow_rows(self) -> list[dict]:
        sp = self._shadow_path()
        if sp and sp.exists():
            with sp.open(newline="", encoding="utf-8") as f:
                return list(csv.DictReader(f))
        return list(getattr(self, "mem_shadows", []))

    def _append_shadows(self, now, shadows) -> None:
        day = now.date().isoformat()
        if any(r.get("date") == day for r in self._shadow_rows()):
            return
        rows = [{"date": day, "window": x["window"], "side": x["side"], "reason": x["reason"],
                 "option": f"{x['expiry']} {x['strike']} {x['opt']}", "entry_time": x["entry_time"],
                 "entry_prem": "" if x["entry_prem"] is None else f"{x['entry_prem']:.2f}",
                 "outcome": x["outcome"], "pnl": x["pnl"], "estimated": "yes" if x["estimated"] else "no"}
                for x in shadows]
        sp = self._shadow_path()
        if not sp:
            self.mem_shadows = getattr(self, "mem_shadows", []) + rows
            return
        new = not sp.exists()
        with sp.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=self.SHADOW_FIELDS)
            if new:
                w.writeheader()
            w.writerows(rows)

    def _filter_report(self) -> str:
        rows = self._shadow_rows()
        if not rows:
            return ""
        lines = []
        for reason in sorted({r["reason"] for r in rows}):
            rs = [r for r in rows if r["reason"] == reason]
            won = sum(1 for r in rs if float(r["pnl"] or 0) > self.cfg.charges)
            net = sum(float(r["pnl"] or 0) - self.cfg.charges for r in rs)
            verdict = f"saved {rupees(-net)[1:]} ✅" if net <= 0 else f"cost {rupees(net)[1:]} ❌"
            lines.append(f"• {reason}: blocked {len(rs)} → {won} would have won, {len(rs) - won} not → {verdict}")
        return "Filters so far:\n" + "\n".join(lines)


# ================================================================ commands
def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(HERE / "nifty_watcher.log", encoding="utf-8"),
                  logging.StreamHandler(sys.stdout)],
    )


def cmd_get_chat_id(cfg: Config) -> None:
    if not cfg.token:
        sys.exit("Put TELEGRAM_BOT_TOKEN in config.env first.")
    r = requests.get(f"https://api.telegram.org/bot{cfg.token}/getUpdates", timeout=10).json()
    found = False
    for upd in r.get("result", []):
        msg = upd.get("message") or upd.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if chat:
            found = True
            print(f"chat id: {chat.get('id')}   ({chat.get('first_name') or chat.get('title')})")
    if not found:
        print("No messages yet. Open your bot in Telegram, tap Start, send 'hi', then run this again.")


def cmd_test(cfg: Config) -> None:
    now = datetime.now(IST)
    src = YahooSource()
    c5 = src.candles_5m(now)
    ltp = src.last_price()
    vl, vp = src.vix(now.date())
    nse = NSEOptions() if cfg.use_nse else None
    exp = nse.expiry() if nse else None
    atm = int(round((ltp or 0) / cfg.step) * cfg.step) if ltp else None
    ce = nse.premium(atm, "CE") if (nse and atm) else None
    last_candle = c5.index[-1].strftime("%d-%b %H:%M") if not c5.empty else "none"
    text = (f"✅ Nifty Watcher test ({now:%d-%b %H:%M} IST)\n"
            f"Nifty last: {f'{ltp:.2f}' if ltp else 'n/a'} | last 5-min candle: {last_candle}\n"
            f"{fmt_vix(vl, pct(vl, vp))}\n"
            f"NSE option chain: {'OK, expiry ' + exp + f', {atm} CE ≈ ' + money(ce) if exp else 'not reachable (alerts still work)'}\n"
            f"Risk ₹{cfg.risk:.0f} = {cfg.sl_pts:.1f} premium pts | Target ₹{cfg.target:.0f} = "
            f"{cfg.tgt_pts:.1f} pts | Lot {cfg.lot}")
    try:
        check = MarketContext(nse, HERE / "events.json").evaluate(now, c5)["message"]
    except Exception as exc:  # noqa: BLE001
        check = f"🧭 Market check failed: {exc}"
    Notifier(cfg).send(text + "\n\n" + check)


def cmd_replay(cfg: Config, day_str: str, send: bool) -> None:
    import yfinance as yf
    d = date.fromisoformat(day_str)
    c5_all = to_ist(yf.Ticker(YahooSource.NIFTY).history(period="60d", interval="5m", auto_adjust=False))
    c5_all = c5_all[[idx.date() <= d for idx in c5_all.index]]
    day_rows = rows_on(c5_all, d)
    if day_rows.empty:
        sys.exit(f"No 5-min data for {d}. Yahoo keeps about 60 days of 5-min candles; pick a trading day.")
    vix = to_ist(yf.Ticker(YahooSource.VIX).history(period="6mo", interval="1d", auto_adjust=False))
    v_day = rows_on(vix, d)
    v_prev = vix[[idx.date() < d for idx in vix.index]]
    vl = float(v_day["Close"].iloc[-1]) if not v_day.empty else None
    vp = float(v_prev["Close"].iloc[-1]) if not v_prev.empty else None
    print(f"Replaying {d} ({len(day_rows)} candles). VIX uses that day's close. No option premiums in replay.")
    eng = Engine(cfg, Notifier(cfg, dry=not send), nse=None, state_dir=Path(tempfile.mkdtemp()), persist=False)
    for idx in day_rows.index:
        now = idx + CANDLE + timedelta(seconds=5)
        closed = c5_all[[i + CANDLE <= now for i in c5_all.index]]
        eng.step(now, closed, float(day_rows.loc[idx, "Close"]), vl, vp)
    print("Replay finished.")


class TickTimeout(Exception):
    pass


class time_limit:  # noqa: N801 - used as a context manager
    """Raise TickTimeout if the block runs longer than `seconds` (Linux/macOS; no-op on Windows)."""

    def __init__(self, seconds: int):
        self.seconds = seconds
        self.enabled = hasattr(signal, "SIGALRM")

    def _raise(self, signum, frame):
        raise TickTimeout()

    def __enter__(self):
        if self.enabled:
            signal.signal(signal.SIGALRM, self._raise)
            signal.alarm(self.seconds)
        return self

    def __exit__(self, *exc):
        if self.enabled:
            signal.alarm(0)
        return False


UNTIL_CLOSE_END = dtime(14, 50)  # cloud mode stops here (GitHub jobs are limited to 6 hours)


def cmd_live(cfg: Config, until_close: bool = False) -> None:
    src = YahooSource()
    nse = NSEOptions() if cfg.use_nse else None
    notifier = Notifier(cfg)
    bias_url = os.environ.get("BIAS_URL") or bias_url_default()
    eng = Engine(cfg, notifier, nse, state_dir=HERE / "state", bias=MorningBias(bias_url),
                 results_path=HERE / "results.csv", context=MarketContext(nse, HERE / "events.json"))
    log.info("Nifty Watcher running. Alerts go to Telegram chat %s. Morning brief: %s",
             cfg.chat_id or "(console)", bias_url or "off")
    if until_close and datetime.now(IST).time() < dtime(8, 30):
        log.info("Started too early (before 8:30 AM IST); the 9:05 start will handle today.")
        return
    if until_close:  # a backup run must not watch a day that is already finished
        today = datetime.now(IST).date().isoformat()
        if any(r.get("date") == today and (r.get("session") or "AM") == "AM" for r in eng._rows()):
            log.info("Today's morning is already logged in results.csv; nothing to do.")
            return
    started_today: Optional[date] = None
    last_ok, gap_warned = time.time(), False
    handed_over: Optional[date] = None
    while True:
        now = datetime.now(IST)
        if (until_close and cfg.x2pm and handed_over != now.date() and now.weekday() < 5
                and X2_HANDOVER <= now.time() < X2_READY):
            handed_over = now.date()     # a 9:30 trade is still open: start the 2 PM run now, in parallel
            try:
                if eng._expiry(now)[1]:
                    start_afternoon_run()
            except Exception:  # noqa: BLE001
                log.exception("Could not start the 2 PM run")
        if until_close:  # one-day mode for GitHub Actions: stop when there's nothing left to watch
            if now.weekday() >= 5:
                log.info("Weekend: nothing to watch.")
                return
            if now.time() >= UNTIL_CLOSE_END:
                log.info("Session over for today.")
                return
            if eng.st and eng.st.day == now.date().isoformat() and eng.st.closed:
                log.info("Done for today (trade finished or no setup).")
                return
        if now.weekday() < 5 and SESSION_START <= now.time() <= SESSION_END:
            if started_today != now.date():
                started_today = now.date()
                if now.time() <= dtime(9, 40):
                    notifier.send(f"🟢 Nifty Watcher is on for {now:%a %d %b}. "
                                  + ("I check the first 15 minutes at 9:30 and alert you if there's a trade."
                                     + (" On expiry day I also check at 2:00 PM." if cfg.x2pm else "")
                                     + (" The 3 PM check runs separately." if cfg.l30 else "")
                                     if cfg.strategy == "FIRST15" else
                                     "Opening range at 9:45, then I'll alert you if a setup forms."))
                else:
                    notifier.send(f"🔄 Nifty Watcher restarted at {now:%H:%M}. I'll repeat today's check and "
                                  f"levels; nothing to act on unless you get ✅ BUY.")
            try:
                with time_limit(60):  # a hung data request must never freeze the bot
                    c5 = src.candles_5m(now)
                    ltp = src.last_price()
                    vl, vp = src.vix(now.date())
                todays = rows_on(c5, now.date())
                fresh = (not todays.empty and
                         (now - todays.index[-1]).total_seconds() < 15 * 60)
                if fresh:
                    last_ok = time.time()
                    if gap_warned:
                        notifier.send("✅ Market data is back. I'm watching again.")
                        gap_warned = False
                eng.step(now, c5, ltp, vl, vp)
            except TickTimeout:
                log.warning("Data fetch took over 60 s; skipped this minute")
            except Exception:  # noqa: BLE001 - never crash the loop
                log.exception("Tick failed; will retry next minute")
            st = eng.st
            if (st and st.seen_data and not st.done and not gap_warned and now.time() >= dtime(9, 30)
                    and time.time() - last_ok > 8 * 60):
                notifier.send(f"⚠️ Data problem: no fresh Nifty data for {(time.time() - last_ok) / 60:.0f} min. "
                              f"I'm retrying every minute. Don't act on old alerts until I say data is back.")
                gap_warned = True
            wait = cfg.poll - (time.time() % cfg.poll) + 3
            time.sleep(wait)
        else:
            time.sleep(30)


L30_READY = dtime(14, 55)
L30_ENTRY = dtime(15, 0)
L30_LAST_ENTRY = dtime(15, 2)
L30_EXIT = dtime(15, 15)


class LastHalf:
    """3 PM rule: late-day momentum. One trade at most, SL only, sold at 3:15 PM."""

    def __init__(self, cfg: Config, notifier: "Notifier", nse, eng: "Engine", src,
                 now_fn=lambda: datetime.now(IST), sleep_fn=time.sleep):
        self.cfg, self.n, self.nse, self.eng, self.src = cfg, notifier, nse, eng, src
        self.now, self.sleep = now_fn, sleep_fn

    def _prev_close(self, today: date) -> Optional[float]:
        y = None
        try:
            daily = self.src._hist(YahooSource.NIFTY, "10d", "1d")
            before = daily[[i.date() < today for i in daily.index]]
            y = float(before["Close"].iloc[-1]) if not before.empty else None
        except Exception:  # noqa: BLE001
            y = None
        n = self.nse.index_prev_close() if self.nse and hasattr(self.nse, "index_prev_close") else None
        if n and (y is None or abs(n / y - 1) < 0.03):
            return n
        return y

    def _ltp(self) -> Optional[float]:
        try:
            with time_limit(30):
                return self.src.last_price()
        except Exception:  # noqa: BLE001
            return None

    def _log(self, day: date, row: dict) -> None:
        base = {k: "" for k in self.eng.FIELDS}
        base.update({"date": day.isoformat(), "session": "PM", "brief": "-"})
        base.update(row)
        self.eng._append_day([base])

    def run(self) -> None:
        now = self.now()
        today = now.date()
        if now.weekday() >= 5 or now.time() > L30_LAST_ENTRY:
            log.info("3 PM rule: nothing to do now.")
            return
        if any(r.get("date") == today.isoformat() and r.get("session") == "PM" for r in self.eng._rows()):
            log.info("3 PM rule: already logged today.")
            return
        while self.now().time() < L30_READY:
            self.sleep(min(600.0, max(5.0, (datetime.combine(today, L30_READY, IST) - self.now()).total_seconds())))
        prev = self._prev_close(today)
        if not prev:
            log.info("3 PM rule: no previous close (holiday or data problem).")
            return
        need = prev * self.cfg.l30_pct / 100
        warned = False
        while self.now().time() < L30_ENTRY:          # 2:55-2:59: heads-up if a signal is likely
            ltp = self._ltp()
            if ltp and not warned and abs(ltp - prev) >= 0.75 * need:
                side = "CALL" if ltp > prev else "PUT"
                opt = "CE" if side == "CALL" else "PE"
                exp, exp_day = self.eng._expiry(self.now())
                strike = self.eng._strike(ltp, side, exp_day)
                self.n.send(f"⚡ GET READY for 3:00 PM: Nifty is {100 * (ltp / prev - 1):+.2f}% vs yesterday's close "
                            f"(needs {self.cfg.l30_pct:g}%).\nIf it holds, I'll send BUY NIFTY {strike} {opt} "
                            f"({short_exp(exp)}) at 3:00. Load it in Groww now. Don't buy yet.\n"
                            f"{groww_option(exp, strike, opt)}")
                warned = True
            self.sleep(15)
        ltp = None
        while ltp is None and self.now().time() <= L30_LAST_ENTRY:
            ltp = self._ltp()
            if ltp is None:
                self.sleep(10)
        now = self.now()
        if ltp is None:
            log.info("3 PM rule: no price at 3:00.")
            return
        move = ltp - prev
        if abs(move) < need:
            self.n.send(f"⏸ 3:00 PM: Nifty is {100 * move / prev:+.2f}% vs yesterday's close (needs "
                        f"{self.cfg.l30_pct:g}% either way). No 3 PM trade today.")
            self._log(today, {"outcome": "NO_TRADE", "note": f"3 PM: {100 * move / prev:+.2f}%"})
            return
        side = "CALL" if move > 0 else "PUT"
        opt = "CE" if side == "CALL" else "PE"
        exp, exp_day = self.eng._expiry(now)
        strike = self.eng._strike(ltp, side, exp_day)
        prem = self.eng._premium(strike, opt)
        lot, sl_rs = self.cfg.lot, self.cfg.l30_sl
        sl = tick_up(prem - sl_rs / lot) if prem else None
        name = f"NIFTY {strike} {opt}"
        word = "up" if side == "CALL" else "down"
        self.n.send(
            f"✅ BUY {name} ({short_exp(exp)}), 1 lot ({lot} qty), 3 PM trade\n"
            + (f"Buy at: ₹{prem:.2f}\nStop-loss: ₹{sl:.2f} (−₹{sl_rs:.0f})\n" if prem else
               f"Buy at: market price\nStop-loss: buy price − ₹{sl_rs / lot:.2f} (−₹{sl_rs:.0f})\n")
            + "Target: none. SELL at 3:15 PM sharp (Groww auto squares off at 3:20).\n"
            f"In Groww: place the stop-loss SELL right after buying.\n"
            f"Why: Nifty is {abs(100 * move / prev):.2f}% {word} from yesterday's close at 3:00 (late-day momentum).\n"
            f"{groww_option(exp, strike, opt)}")
        entry_time, entry_spot = now.strftime("%H:%M"), ltp
        outcome, exit_prem, est = None, None, prem is None
        while outcome is None:
            self.sleep(20)
            now = self.now()
            spot = self._ltp() or entry_spot
            cur = self.eng._premium(strike, opt) if prem else None
            against = (entry_spot - spot) if side == "CALL" else (spot - entry_spot)
            if (cur is not None and sl is not None and cur <= sl) or \
                    (cur is None and against >= (sl_rs / lot) / self.cfg.delta_est):
                outcome, exit_prem = "STOP", cur
                self.n.send(f"🛑 SELL {name} now: stop-loss hit (≈ −₹{sl_rs:.0f}). Done for today.")
            elif now.time() >= L30_EXIT:
                outcome, exit_prem = "TIME", cur
                if cur is not None and prem:
                    gross_now = (cur - prem) * lot
                    self.n.send(f"⏰ SELL {name} now: 3:15 PM exit (≈ ₹{cur:.2f}, {rupees(gross_now)}). Done for today.")
                else:
                    self.n.send(f"⏰ SELL {name} now: 3:15 PM exit. Check the P&L in Groww. Done for today.")
            if outcome is None and cur is None:
                est = True
            last_spot = spot
        if outcome == "STOP":
            gross = -sl_rs
        elif exit_prem is not None and prem:
            gross = (exit_prem - prem) * lot
        else:
            move_for = (last_spot - entry_spot) if side == "CALL" else (entry_spot - last_spot)
            gross = max(-sl_rs, move_for * self.cfg.delta_est * lot)
            est = True
        self._log(today, {"outcome": outcome, "side": side, "option": f"{exp} {strike} {opt}",
                          "entry_time": entry_time, "entry_prem": "" if prem is None else f"{prem:.2f}",
                          "exit_time": now.strftime("%H:%M"),
                          "exit_prem": "" if exit_prem is None else f"{exit_prem:.2f}",
                          "pnl_gross": round(gross), "pnl_net": round(gross - self.cfg.charges),
                          "estimated": "yes" if est else "no", "note": f"3 PM: {100 * move / prev:+.2f}%"})
        self.n.send(f"📋 3 PM paper trade, {now:%a %d %b}\nBUY {name}: {rupees(gross)}, about "
                    f"{rupees(gross - self.cfg.charges)} after charges"
                    + (" (estimated)" if est else "") + f"\n{self.eng._scorecard()}")


X2_HANDOVER = dtime(13, 30)   # if the morning run is still busy (open 9:30 trade), start the 2 PM run now
X2_READY = dtime(13, 55)
X2_ENTRY = dtime(14, 0)
X2_LAST_ENTRY = dtime(14, 2)
X2_EXIT = dtime(15, 0)


def start_afternoon_run() -> bool:
    """Start the separate afternoon GitHub run (2 PM rule). Only works inside GitHub Actions."""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        log.info("Not on GitHub Actions: not starting a separate afternoon run.")
        return False
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/nifty-watcher.yml/dispatches",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                      json={"ref": "main", "inputs": {"mode": "afternoon"}}, timeout=20)
    log.info("Started the 2 PM run: HTTP %s", r.status_code)
    return r.status_code == 204


class ExpiryTwoPM:
    """2 PM expiry rule: on expiry day, at 2:00 PM, if Nifty is X2PM_PCT or more away from today's open, buy
    1-ITM in that direction. No stop-loss (any stop of ₹1,000 or less broke it on real prices), target
    X2PM_TARGET_RUPEES, sell at 3:00 PM. Paper alerts: real prices 2021-26 gave 92 trades, 71% wins,
    avg about +₹550 after costs, worst −₹3,639."""

    def __init__(self, cfg: Config, notifier: "Notifier", nse, eng: "Engine", src,
                 now_fn=lambda: datetime.now(IST), sleep_fn=time.sleep):
        self.cfg, self.n, self.nse, self.eng, self.src = cfg, notifier, nse, eng, src
        self.now, self.sleep = now_fn, sleep_fn

    def _ltp(self) -> Optional[float]:
        try:
            with time_limit(30):
                return self.src.last_price()
        except Exception:  # noqa: BLE001
            return None

    def _open(self, today: date) -> Optional[float]:
        n = None
        try:
            n = self.nse.index_open() if self.nse and hasattr(self.nse, "index_open") else None
        except Exception:  # noqa: BLE001
            n = None
        y = None
        try:
            c5 = rows_on(self.src.candles_5m(self.now()), today)
            y = float(c5["Open"].iloc[0]) if not c5.empty else None
        except Exception:  # noqa: BLE001
            y = None
        if n and (y is None or abs(n / y - 1) < 0.01):
            return n
        return y or n

    def _log(self, day: date, row: dict) -> None:
        base = {k: "" for k in self.eng.FIELDS}
        base.update({"date": day.isoformat(), "session": "X2", "brief": "-"})
        base.update(row)
        self.eng._append_day([base])

    def run(self) -> None:
        now = self.now()
        today = now.date()
        if now.weekday() >= 5 or now.time() > X2_LAST_ENTRY:
            log.info("2 PM expiry rule: nothing to do now.")
            return
        if any(r.get("date") == today.isoformat() and r.get("session") == "X2" for r in self.eng._rows()):
            log.info("2 PM expiry rule: already logged today.")
            return
        exp, exp_day = self.eng._expiry(now)
        if not exp_day:
            log.info("2 PM expiry rule: today is not expiry day (%s).", exp)
            return
        while self.now().time() < X2_READY:
            self.sleep(min(600.0, max(5.0, (datetime.combine(today, X2_READY, IST) - self.now()).total_seconds())))
        open_ = self._open(today)
        if not open_:
            log.info("2 PM expiry rule: no opening price (data problem).")
            return
        need = open_ * self.cfg.x2pm_pct / 100
        warned = False
        while self.now().time() < X2_ENTRY:          # 1:55-1:59: heads-up if a signal is likely
            ltp = self._ltp()
            if ltp and not warned and abs(ltp - open_) >= 0.75 * need:
                side = "CALL" if ltp > open_ else "PUT"
                opt = "CE" if side == "CALL" else "PE"
                strike = self.eng._strike(ltp, side, True)
                self.n.send(f"⚡ GET READY for 2:00 PM (expiry day): Nifty is {100 * (ltp / open_ - 1):+.2f}% vs "
                            f"today's open (needs {self.cfg.x2pm_pct:g}%).\nIf it holds, I'll send BUY NIFTY {strike} "
                            f"{opt} (expires today) at 2:00. Load it in Groww now. Don't buy yet.\n"
                            f"{groww_option(exp, strike, opt)}")
                warned = True
            self.sleep(15)
        ltp = None
        while ltp is None and self.now().time() <= X2_LAST_ENTRY:
            ltp = self._ltp()
            if ltp is None:
                self.sleep(10)
        now = self.now()
        if ltp is None:
            log.info("2 PM expiry rule: no price at 2:00.")
            return
        move = ltp - open_
        if abs(move) < need:
            self.n.send(f"⏸ 2:00 PM (expiry day): Nifty is {100 * move / open_:+.2f}% vs today's open (needs "
                        f"{self.cfg.x2pm_pct:g}% either way). No 2 PM trade today.")
            self._log(today, {"outcome": "NO_TRADE", "note": f"2 PM expiry: {100 * move / open_:+.2f}%"})
            return
        side = "CALL" if move > 0 else "PUT"
        opt = "CE" if side == "CALL" else "PE"
        strike = self.eng._strike(ltp, side, True)
        prem = self.eng._premium(strike, opt)
        lot, tgt_rs = self.cfg.lot, self.cfg.x2pm_target
        tgt = tick_up(prem + tgt_rs / lot) if prem else None
        name = f"NIFTY {strike} {opt}"
        word = "up" if side == "CALL" else "down"
        self.n.send(
            f"✅ BUY {name} (expires today), 1 lot ({lot} qty), 2 PM expiry trade\n"
            "📝 PAPER: don't use real money on this rule yet.\n"
            + (f"Buy at: ₹{prem:.2f}\nTarget: ₹{tgt:.2f} (+₹{tgt_rs:,.0f})\n" if prem else
               f"Buy at: market price\nTarget: buy price + ₹{tgt_rs / lot:.2f} (+₹{tgt_rs:,.0f})\n")
            + "Stop-loss: NONE (this rule only worked without one). A bad day can cost ₹3,000-4,000.\n"
            "SELL at 3:00 PM if the target isn't hit.\n"
            f"Why: expiry day, Nifty is {abs(100 * move / open_):.2f}% {word} from today's open at 2:00 PM.\n"
            f"{groww_option(exp, strike, opt)}")
        entry_time, entry_spot = now.strftime("%H:%M"), ltp
        outcome, exit_prem, est, last_spot = None, None, prem is None, ltp
        while outcome is None:
            self.sleep(20)
            now = self.now()
            spot = self._ltp() or last_spot
            cur = self.eng._premium(strike, opt) if prem else None
            fav = (spot - entry_spot) if side == "CALL" else (entry_spot - spot)
            if (cur is not None and tgt is not None and cur >= tgt) or \
                    (cur is None and fav >= (tgt_rs / lot) / self.cfg.delta_est):
                outcome, exit_prem = "TARGET", cur
                self.n.send(f"🎯 SELL {name} now: target hit (≈ +₹{tgt_rs:,.0f}). Done for today.")
            elif now.time() >= X2_EXIT:
                outcome, exit_prem = "TIME", cur
                if cur is not None and prem:
                    self.n.send(f"⏰ SELL {name} now: 3:00 PM exit (≈ ₹{cur:.2f}, {rupees((cur - prem) * lot)}). "
                                f"Done for today.")
                else:
                    self.n.send(f"⏰ SELL {name} now: 3:00 PM exit. Check the P&L in Groww. Done for today.")
            if outcome is None and cur is None:
                est = True
            last_spot = spot
        if outcome == "TARGET":
            gross = tgt_rs
        elif exit_prem is not None and prem:
            gross = (exit_prem - prem) * lot
        else:
            move_for = (last_spot - entry_spot) if side == "CALL" else (entry_spot - last_spot)
            gross = move_for * self.cfg.delta_est * lot
            est = True
        self._log(today, {"outcome": outcome, "side": side, "option": f"{exp} {strike} {opt}",
                          "entry_time": entry_time, "entry_prem": "" if prem is None else f"{prem:.2f}",
                          "exit_time": now.strftime("%H:%M"),
                          "exit_prem": "" if exit_prem is None else f"{exit_prem:.2f}",
                          "pnl_gross": round(gross), "pnl_net": round(gross - self.cfg.charges),
                          "estimated": "yes" if est else "no", "note": f"2 PM expiry: {100 * move / open_:+.2f}%"})
        self.n.send(f"📋 2 PM expiry paper trade, {now:%a %d %b}\nBUY {name}: {rupees(gross)}, about "
                    f"{rupees(gross - self.cfg.charges)} after charges"
                    + (" (estimated)" if est else "") + f"\n{self.eng._scorecard()}")


def cmd_afternoon(cfg: Config) -> None:
    if not cfg.l30 and not cfg.x2pm:
        log.info("Afternoon rules are switched off (L30=0, X2PM=0).")
        return
    src = YahooSource()
    nse = NSEOptions() if cfg.use_nse else None
    notifier = Notifier(cfg)
    eng = Engine(cfg, notifier, nse, state_dir=HERE / "state", persist=False, results_path=HERE / "results.csv")
    if cfg.x2pm:
        ExpiryTwoPM(cfg, notifier, nse, eng, src).run()
    if cfg.l30:
        LastHalf(cfg, notifier, nse, eng, src).run()


def cmd_merge_results(cfg: Config, other: str) -> None:
    """Add rows from another copy of results.csv that are missing here (by date + session). The morning and the
    2 PM run can both finish a day; each merges its rows into the latest file before saving."""
    eng = Engine(cfg, Notifier(cfg, dry=True), None, state_dir=Path(tempfile.mkdtemp()), persist=False,
                 results_path=HERE / "results.csv")
    with open(other, newline="", encoding="utf-8") as f:
        mine = list(csv.DictReader(f))
    groups: dict = {}
    for r in mine:
        groups.setdefault((r.get("date"), r.get("session") or "AM"), []).append(r)
    for rows in groups.values():
        eng._append_day(rows)
    log.info("Merged %d session(s) from %s", len(groups), other)


def main() -> None:
    ap = argparse.ArgumentParser(description="Read-only Nifty 50 intraday alert bot (Telegram).")
    ap.add_argument("--config", default=str(HERE / "config.env"))
    ap.add_argument("--get-chat-id", action="store_true", help="print your Telegram chat id")
    ap.add_argument("--test", action="store_true", help="check data sources and send a test message")
    ap.add_argument("--replay", metavar="YYYY-MM-DD", help="replay a past trading day")
    ap.add_argument("--send", action="store_true", help="with --replay: also send replay alerts to Telegram")
    ap.add_argument("--until-close", action="store_true",
                    help="watch today only and exit by 2:50 PM (for GitHub Actions / cloud runs)")
    ap.add_argument("--afternoon", action="store_true",
                    help="run today's afternoon rules (2 PM expiry rule; 3 PM rule if L30=1)")
    ap.add_argument("--merge-results", metavar="CSV", help="merge rows from another results.csv into this one")
    args = ap.parse_args()

    setup_logging()
    cfg = load_config(Path(args.config))
    if args.get_chat_id:
        cmd_get_chat_id(cfg)
    elif args.test:
        cmd_test(cfg)
    elif args.replay:
        cmd_replay(cfg, args.replay, args.send)
    elif args.afternoon:
        cmd_afternoon(cfg)
    elif args.merge_results:
        cmd_merge_results(cfg, args.merge_results)
    else:
        cmd_live(cfg, until_close=args.until_close)


if __name__ == "__main__":
    main()
