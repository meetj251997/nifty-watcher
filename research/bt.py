"""Research backtester: Nifty 1-minute candles (2017-2026) -> 1 lot ITM option buying, modelled premiums."""
from __future__ import annotations

import numpy as np
import pandas as pd
from datetime import date, timedelta
from scipy.special import ndtr

LOT = 65
COST = 90.0          # ₹ per round trip: brokerage+taxes ~60 + bid/ask slippage ~30
STEP = 50
z = np.load("/home/claude/research/work/nifty1m.npz")
DAYS = [date.fromisoformat(s) for s in z["days"]]
O, H, L, C = z["O"], z["H"], z["L"], z["C"]
N = len(DAYS)
TSET = set(DAYS)

# ---------------------------------------------------------------- day features
close = C[:, -1]
prev_close = np.r_[np.nan, close[:-1]]
prev_high = np.r_[np.nan, H.max(1)[:-1]]
prev_low = np.r_[np.nan, L.min(1)[:-1]]
gap = (O[:, 0] / prev_close - 1) * 100
logret = np.r_[np.nan, np.diff(np.log(close))]
rv20 = pd.Series(logret).rolling(20, min_periods=10).std().values * np.sqrt(252)
IV_RAW = np.clip(np.nan_to_num(rv20, nan=0.15), 0.08, 0.60)
# calibrated on the bot's real December premiums: implied ≈ 0.82 × realised (≈0.70 on expiry day)
IV = IV_RAW * 0.82
YEAR = np.array([d.year for d in DAYS])
MONTH = np.array([d.year * 100 + d.month for d in DAYS])
WEEKDAY = np.array([d.weekday() for d in DAYS])


def _expiry_for(d: date) -> date:
    def back(e):                      # a holiday expiry moves to the trading day before it (not before d)
        if e > DAYS[-1]:
            return e
        while e not in TSET and e > d:
            e -= timedelta(days=1)
        return e
    if d < date(2019, 2, 11):          # before weekly options: monthly, last Thursday
        y, m = d.year, d.month
        while True:
            last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
            e = back(last - timedelta(days=(last.weekday() - 3) % 7))
            if e >= d:
                return e
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    wd = 1 if d >= date(2025, 9, 1) else 3     # Tuesday from Sep 2025, Thursday before
    return back(d + timedelta(days=(wd - d.weekday()) % 7))


EXP = [_expiry_for(d) for d in DAYS]
DI = {d: i for i, d in enumerate(DAYS)}


def _dte():
    out = np.zeros(N)
    j = 0
    for i in range(N):
        e = EXP[i]
        if e == DAYS[i]:
            out[i] = 0
            continue
        # count trading days in (d, e]
        k = i + 1
        cnt = 0
        while k < N and DAYS[k] <= e:
            cnt += 1
            k += 1
        if k >= N and e > DAYS[-1]:          # beyond data: count weekdays
            dd = DAYS[-1] + timedelta(days=1)
            while dd <= e:
                cnt += dd.weekday() < 5
                dd += timedelta(days=1)
        out[i] = cnt
    return out


DTE = _dte()
IS_EXP = DTE == 0


def t_years(i: int, m) -> np.ndarray:
    """Time to expiry (years, trading time) at minute m of day i."""
    rem_today = (375 - np.asarray(m, dtype=float)) / 375.0
    return np.maximum((DTE[i] + rem_today) / 252.0, 1.0 / (375 * 252))


def bs(spot, k, t, sig, call: bool):
    spot = np.asarray(spot, dtype=float)
    st = sig * np.sqrt(t)
    d1 = (np.log(spot / k) + 0.5 * st * st) / st
    d2 = d1 - st
    if call:
        return spot * ndtr(d1) - k * ndtr(d2)
    return k * ndtr(-d2) - spot * ndtr(-d1)


def strike_for(spot: float, call: bool) -> float:
    atm = round(spot / STEP) * STEP
    return atm - STEP if call else atm + STEP


# ---------------------------------------------------------------- trade paths
def path(i: int, m: int, call: bool, end: int = 370):
    """Entry at minute m open of day i. Returns entry premium and per-minute fav/adv/close premiums m..end."""
    spot0 = O[i, m]
    k = strike_for(spot0, call)
    ms = np.arange(m, end + 1)
    t = t_years(i, ms)
    sig = sig_for(i)
    p0 = float(bs(spot0, k, t_years(i, m), sig, call))
    hi, lo, cl = H[i, m:end + 1], L[i, m:end + 1], C[i, m:end + 1]
    ph, pl, pc = bs(hi, k, t, sig, call), bs(lo, k, t, sig, call), bs(cl, k, t, sig, call)
    fav = ph if call else pl
    adv = pl if call else ph
    return p0, fav, adv, pc, ms


def exits(p0, fav, adv, pc, ms, sl_rs, tgt_rs, tmax):
    """₹ P&L (before costs) and exit minute for one trade. tgt_rs None = no target. tmax = last minute to hold."""
    n = int(np.searchsorted(ms, tmax, side="right"))
    fav, adv, pc = fav[:n], adv[:n], pc[:n]
    sl = p0 - sl_rs / LOT
    hit_sl = np.flatnonzero(adv <= sl)
    first_sl = hit_sl[0] if hit_sl.size else n
    first_tg = n
    if tgt_rs is not None:
        tg = p0 + tgt_rs / LOT
        hit_tg = np.flatnonzero(fav >= tg)
        first_tg = hit_tg[0] if hit_tg.size else n
    if first_sl == n and first_tg == n:
        return (pc[n - 1] - p0) * LOT, int(ms[n - 1]), "T"
    if first_sl <= first_tg:          # same minute -> assume SL first (conservative)
        return -float(sl_rs), int(ms[first_sl]), "S"
    return float(tgt_rs), int(ms[first_tg]), "G"


# ---------------------------------------------------------------- helpers for signals
def ema(x, span):
    return pd.Series(x).ewm(span=span, adjust=False).mean().values


def five_min(i):
    """5-min closes of day i (index b -> candle covering minutes 5b..5b+4), closes known at minute 5b+5."""
    c = C[i].reshape(75, 5)[:, -1]
    h = H[i].reshape(75, 5).max(1)
    l = L[i].reshape(75, 5).min(1)
    return h, l, c


def stats(pnl: np.ndarray, years: np.ndarray, months: np.ndarray) -> dict:
    if pnl.size == 0:
        return {"n": 0}
    eq = np.cumsum(pnl)
    dd = float((eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min())
    ym = pd.Series(pnl).groupby(months).sum()
    yy = pd.Series(pnl).groupby(years).sum()
    return {"n": int(pnl.size), "net": float(pnl.sum()), "win": float((pnl > 0).mean()),
            "avg": float(pnl.mean()), "dd": dd, "pos_months": float((ym > 0).mean()),
            "pos_years": float((yy > 0).mean()), "years": {int(k): round(float(v)) for k, v in yy.items()}}


IV_EXPDAY = IV_RAW * 0.70
def sig_for(i):
    return IV_EXPDAY[i] if IS_EXP[i] else IV[i]
