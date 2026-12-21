"""P&L grid on REAL 1-minute Nifty option prices (runs on GitHub Actions).

For every trading day (nearest weekly expiry), entry time, direction and exit plan, compute the ₹ P&L (1 lot = 65,
BEFORE costs) of:
  BUY  : buy one 1-ITM option (CE if direction up, PE if down)
  SPRD : debit spread: buy 1-ITM, sell the strike 150 points further out (same type)
  FLY  : short iron fly: sell ATM CE+PE, buy wings +/-W (W = 200, 300)
Entry is ONE MINUTE LATE: the signal is known at the start of bar e (spot close of bar e-1); we buy at the close of
bar e. Stops on single options use the bar low (a real stop order); spreads/flies use minute closes.

Output (committed): research/real/out/grid.npz  -- P&L numbers only, no option prices.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from real_replay import norm, log, OUT  # noqa: E402

LOT = 65
NK = 25                      # strikes ATM0-600 .. ATM0+600
HALF = NK // 2
E_LIST = [15, 30, 45, 75, 105, 165, 225, 285, 345]          # 9:30 9:45 10:00 10:30 11:00 12:00 13:00 14:00 15:00
X_LIST = ["+30", "+60", 330, 360]                           # exit: 30/60 min later, 14:45, 15:15
import os as _os
BUY_SL = [int(x) for x in _os.environ.get("GRID_SL", "500,1000,0").split(",")]
BUY_TG = [int(x) for x in _os.environ.get("GRID_TG", "0,750,1500").split(",")]
SP_TG_ENV = _os.environ.get("GRID_SP_TG")
SP_SL = [500, 0]
SP_TG = [int(x) for x in SP_TG_ENV.split(",")] if SP_TG_ENV else [0, 750, 1500]
FLY_E = [15, 45, 105, 165, 225, 285]
FLY_W = [200, 300]
FLY_X = [330, 360]
FLY_SL = [1000, 2000, 0]
FLY_TG = [0, 500, 1000]


def xmin(e, x):
    return min(e + int(x[1:]), 360) if isinstance(x, str) else x


def build_day(dfd: pd.DataFrame, atm0: int):
    """-> O,H,L,C arrays [2 types, NK strikes, 375] with closes forward-filled, NaN before first trade."""
    arr = np.full((4, 2, NK, 375), np.nan, dtype=np.float32)
    k = ((dfd["strike"].astype(float) - atm0) / 50).round().astype(int) + HALF
    ok = (k >= 0) & (k < NK) & (dfd["m"] >= 0) & (dfd["m"] < 375) & dfd["typ"].isin(["CE", "PE"])
    d = dfd[ok]
    t = (d["typ"] == "PE").astype(int).values
    kk = k[ok].values
    mm = d["m"].values
    for j, c in enumerate(("open", "high", "low", "close")):
        arr[j, t, kk, mm] = d[c].values
    C = pd.DataFrame(arr[3].reshape(-1, 375)).ffill(axis=1).values.reshape(2, NK, 375)
    O = np.where(np.isnan(arr[0]), C, arr[0])
    H = np.where(np.isnan(arr[1]), C, arr[1])
    L = np.where(np.isnan(arr[2]), C, arr[2])
    return O, H, L, C


def entry_px(C, t, k, e):
    for j in (e, e + 1, e + 2):
        if j < 375 and np.isfinite(C[t, k, j]) and C[t, k, j] > 0:
            return float(C[t, k, j]), j
    return np.nan, None


def buy_pnl(O, H, L, C, t, k, e):
    """All BUY exit plans for one option -> array [len(X), len(SL), len(TG)]."""
    out = np.full((len(X_LIST), len(BUY_SL), len(BUY_TG)), np.nan, dtype=np.float32)
    if not (0 <= k < NK):
        return out
    p0, j0 = entry_px(C, t, k, e)
    if j0 is None:
        return out
    for xi, x in enumerate(X_LIST):
        X = xmin(e, x)
        if X <= j0:
            continue
        o, h, l, c = O[t, k, j0 + 1:X + 1], H[t, k, j0 + 1:X + 1], L[t, k, j0 + 1:X + 1], C[t, k, j0 + 1:X + 1]
        n = len(c)
        if n == 0 or not np.isfinite(c[-1]):
            continue
        for si, sl in enumerate(BUY_SL):
            slv = p0 - sl / LOT if sl else -np.inf
            hs = np.flatnonzero(l <= slv)
            fs = hs[0] if hs.size else n
            for gi, tg in enumerate(BUY_TG):
                tgv = p0 + tg / LOT if tg else np.inf
                hg = np.flatnonzero(h >= tgv)
                fg = hg[0] if hg.size else n
                if fs == n and fg == n:
                    v = (c[-1] - p0) * LOT
                elif fs <= fg:
                    v = (min(slv, o[fs]) - p0) * LOT
                else:
                    v = tg
                out[xi, si, gi] = v
    return out


def path_pnl(val, e, sign, sls, tgs, xs):
    """Generic combo on minute closes. val: combo value per minute (premium points). sign +1 = long the combo,
    -1 = short (credit). Returns [len(xs), len(sls), len(tgs)] ₹."""
    out = np.full((len(xs), len(sls), len(tgs)), np.nan, dtype=np.float32)
    j0 = next((j for j in (e, e + 1, e + 2) if j < 375 and np.isfinite(val[j])), None)
    if j0 is None:
        return out
    pnl = (val - val[j0]) * LOT * sign
    for xi, x in enumerate(xs):
        X = xmin(e, x)
        if X <= j0:
            continue
        p = pnl[j0 + 1:X + 1]
        if p.size == 0 or not np.isfinite(p[-1]):
            continue
        for si, sl in enumerate(sls):
            hs = np.flatnonzero(p <= -sl) if sl else np.array([], int)
            fs = hs[0] if hs.size else p.size
            for gi, tg in enumerate(tgs):
                hg = np.flatnonzero(p >= tg) if tg else np.array([], int)
                fg = hg[0] if hg.size else p.size
                if fs == p.size and fg == p.size:
                    out[xi, si, gi] = p[-1]
                elif fs <= fg:
                    out[xi, si, gi] = p[fs]
                else:
                    out[xi, si, gi] = p[fg]
    return out


def main():
    from huggingface_hub import HfApi, hf_hub_download
    t0 = time.time()
    repo = "thetrademarkk/india-index-options-1m"
    files = HfApi().list_repo_files(repo, repo_type="dataset")
    idx_file = next(f for f in files if f.startswith("index/") and Path(f).stem.upper() == "NIFTY")
    sp = norm_spot(pd.read_parquet(hf_hub_download(repo, idx_file, repo_type="dataset", local_dir="/tmp/hfA")))
    log("spot days", sp["day"].nunique(), sp["day"].min(), sp["day"].max())
    spot = {d: g.set_index("m")["close"].reindex(range(375)).ffill().bfill().values for d, g in sp.groupby("day")}
    sopen = {d: g.sort_values("m")["open"].iloc[0] for d, g in sp.groupby("day")}
    exps = sorted(pd.to_datetime(Path(f).stem).strftime("%Y-%m-%d") for f in files if f.startswith("options/NIFTY/"))
    days = sorted(d for d in spot if exps and d <= exps[-1])
    nearest = {}
    for d in days:
        e = next((x for x in exps if x >= d), None)
        if e and (pd.Timestamp(e) - pd.Timestamp(d)).days <= 7:
            nearest[d] = e
    days = [d for d in days if d in nearest]
    D = len(days)
    log("days with a weekly expiry file", D)
    di = {d: i for i, d in enumerate(days)}
    BUY = np.full((D, len(E_LIST), 2, len(X_LIST), len(BUY_SL), len(BUY_TG)), np.nan, dtype=np.float32)
    SPR = np.full((D, len(E_LIST), 2, len(X_LIST), len(SP_SL), len(SP_TG)), np.nan, dtype=np.float32)
    FLY = np.full((D, len(FLY_E), len(FLY_W), len(FLY_X), len(FLY_SL), len(FLY_TG)), np.nan, dtype=np.float32)
    FLYCR = np.full((D, len(FLY_E), len(FLY_W)), np.nan, dtype=np.float32)     # credit received (points)
    BUYP0 = np.full((D, len(E_LIST), 2), np.nan, dtype=np.float32)            # entry premium (for sizing info)
    by_exp = {}
    for d, e in nearest.items():
        by_exp.setdefault(e, []).append(d)
    for n_e, (e, dlist) in enumerate(sorted(by_exp.items())):
        f = f"options/NIFTY/{e}.parquet"
        try:
            raw = pd.read_parquet(hf_hub_download(repo, f, repo_type="dataset", local_dir="/tmp/hfA"))
        except Exception as ex:                                   # noqa: BLE001
            log("skip", f, repr(ex)[:100])
            continue
        df = norm(raw)
        df = df[df["expiry"] == e] if df["expiry"].notna().any() else df
        for d in dlist:
            dfd = df[df["day"] == d]
            if dfd.empty:
                continue
            atm0 = int(round(sopen[d] / 50) * 50)
            O, H, L, C = build_day(dfd, atm0)
            s = spot[d]
            i = di[d]
            for ei, en in enumerate(E_LIST):
                ref = s[en - 1]                                  # spot known at the signal time
                atm = int(round(ref / 50) * 50)
                ka = (atm - atm0) // 50 + HALF
                for dirn in (0, 1):                              # 0 = up (CE), 1 = down (PE)
                    k1 = ka - 1 if dirn == 0 else ka + 1         # 1-ITM
                    BUY[i, ei, dirn] = buy_pnl(O, H, L, C, dirn, k1, en)
                    if 0 <= k1 < NK:
                        BUYP0[i, ei, dirn] = entry_px(C, dirn, k1, en)[0]
                    k2 = k1 + 3 if dirn == 0 else k1 - 3         # 150 points further out
                    if 0 <= k1 < NK and 0 <= k2 < NK:
                        val = C[dirn, k1] - C[dirn, k2]
                        SPR[i, ei, dirn] = path_pnl(val, en, +1, SP_SL, SP_TG, X_LIST)
            for fi, en in enumerate(FLY_E):
                atm = int(round(s[en - 1] / 50) * 50)
                ka = (atm - atm0) // 50 + HALF
                for wi, w in enumerate(FLY_W):
                    kw = w // 50
                    if not (0 <= ka - kw and ka + kw < NK):
                        continue
                    val = C[0, ka] + C[1, ka] - C[0, ka + kw] - C[1, ka - kw]
                    FLY[i, fi, wi] = path_pnl(val, en, -1, FLY_SL, FLY_TG, FLY_X)
                    j0 = next((j for j in (en, en + 1, en + 2) if np.isfinite(val[j])), None)
                    if j0 is not None:
                        FLYCR[i, fi, wi] = val[j0]
        log(f"{n_e + 1}/{len(by_exp)} {e} days {len(dlist)} t={time.time() - t0:.0f}s")
    np.savez_compressed(OUT / _os.environ.get("GRID_OUT", "grid.npz"), days=np.array(days), E=np.array(E_LIST), X=np.array([str(x) for x in X_LIST]),
                        BUY_SL=BUY_SL, BUY_TG=BUY_TG, SP_SL=SP_SL, SP_TG=SP_TG, FLY_E=FLY_E, FLY_W=FLY_W,
                        FLY_X=FLY_X, FLY_SL=FLY_SL, FLY_TG=FLY_TG, BUY=BUY, SPR=SPR, FLY=FLY, FLYCR=FLYCR, BUYP0=BUYP0)
    log("grid saved", D, "days", f"{time.time() - t0:.0f}s",
        "BUY filled", float(np.isfinite(BUY).mean()), "SPR", float(np.isfinite(SPR).mean()), "FLY", float(np.isfinite(FLY).mean()))


def norm_spot(raw):
    cols = {c.lower(): c for c in raw.columns}
    raw = raw.rename(columns={v: k for k, v in cols.items()})
    ts = pd.to_datetime(raw["timestamp"])
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    out = pd.DataFrame({"day": ts.dt.strftime("%Y-%m-%d"), "m": (ts.dt.hour * 60 + ts.dt.minute) - 555,
                        "open": raw["open"].astype(float), "close": raw["close"].astype(float)})
    return out[(out["m"] >= 0) & (out["m"] < 375)]


if __name__ == "__main__":
    main()
