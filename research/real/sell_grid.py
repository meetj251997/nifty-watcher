"""Option-SELLING strategies on REAL 1-minute Nifty option prices (runs on GitHub Actions).

STR  : short straddle / strangle (CE at ATM+off, PE at ATM-off) with a per-leg stop-loss (% of that leg's price),
       optional "move the other leg's stop to cost after one leg stops", optional hedge wings (buy +/-400 from ATM).
       This is the family of the public "9:20 straddle" strategies.
SELL1: sell ONE option (CE or PE; ATM or 1-OTM) with a per-leg stop -- the seller's version of a directional view.
Entry at the close of the entry minute (about one minute after the entry time). Stops trigger on the bar HIGH
(a real SL-M order) and fill at the stop price or the bar open if it gapped through. P&L in ₹ for 1 lot, BEFORE
costs. Output: research/real/out/sell_grid.npz (P&L numbers only).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from real_replay import norm, log, OUT                     # noqa: E402
from grid_real import build_day, norm_spot, NK, HALF, LOT    # noqa: E402

E_LIST = [1, 5, 15, 30, 45, 75, 105, 165, 225]               # 9:16 9:20 9:30 9:45 10:00 10:30 11:00 12:00 13:00
OFF = [0, 100, 200]                                          # straddle / strangle offsets
SLP = [0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.0]              # per-leg stop as fraction of entry price (0 = none)
X_LIST = [330, 355, 360]                                     # 14:45, 15:10, 15:15
WING = 400
S1_SL = [0.20, 0.30, 0.50, 1.00, 0.0]
S1_X = [330, 360]


def leg(O, H, C, t, k, e, X):
    """Short one option at the close of bar e. Returns p0 and arrays (open, high, close) for bars e+1..X."""
    if not (0 <= k < NK):
        return None
    p0 = C[t, k, e]
    if not np.isfinite(p0) or p0 <= 0:
        return None
    sl = slice(e + 1, X + 1)
    o, h, c = O[t, k, sl], H[t, k, sl], C[t, k, sl]
    if c.size == 0 or not np.isfinite(c[-1]):
        return None
    return float(p0), o, h, c


def stop_time(h, level, start=0):
    hit = np.flatnonzero(h[start:] >= level)
    return start + hit[0] if hit.size else None


def short_result(p0, o, h, c, slp, move_to_cost_from=None):
    """₹ P&L of a short leg and the bar index it stopped at (None = held to the end)."""
    n = c.size
    lvl = p0 * (1 + slp) if slp else np.inf
    t1 = stop_time(h, lvl)
    t_end, lvl_used = (t1, lvl) if t1 is not None else (None, None)
    if move_to_cost_from is not None and (t1 is None or t1 > move_to_cost_from):
        t2 = stop_time(h, p0, move_to_cost_from + 1)
        if t2 is not None and (t1 is None or t2 < t1):
            t_end, lvl_used = t2, p0
    if t_end is None:
        return (p0 - c[-1]) * LOT, None
    px = max(lvl_used, o[t_end]) if np.isfinite(o[t_end]) else lvl_used
    return (p0 - px) * LOT, t_end


def main():
    from huggingface_hub import HfApi, hf_hub_download
    t0 = time.time()
    repo = "thetrademarkk/india-index-options-1m"
    files = HfApi().list_repo_files(repo, repo_type="dataset")
    idx_file = next(f for f in files if f.startswith("index/") and Path(f).stem.upper() == "NIFTY")
    sp = norm_spot(pd.read_parquet(hf_hub_download(repo, idx_file, repo_type="dataset", local_dir="/tmp/hfA")))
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
    di = {d: i for i, d in enumerate(days)}
    STR = np.full((D, len(E_LIST), len(OFF), len(SLP), len(X_LIST), 2, 2), np.nan, dtype=np.float32)  # [.., stc, wings]
    STRP = np.full((D, len(E_LIST), len(OFF)), np.nan, dtype=np.float32)          # premium collected (points)
    S1 = np.full((D, len(E_LIST), 2, 2, len(S1_SL), len(S1_X)), np.nan, dtype=np.float32)  # [dir: 0 sell CE 1 sell PE, kind: 0 ATM 1 1-OTM]
    by_exp = {}
    for d, e in nearest.items():
        by_exp.setdefault(e, []).append(d)
    for n_e, (e, dlist) in enumerate(sorted(by_exp.items())):
        try:
            raw = pd.read_parquet(hf_hub_download(repo, f"options/NIFTY/{e}.parquet", repo_type="dataset", local_dir="/tmp/hfA"))
        except Exception as ex:                                   # noqa: BLE001
            log("skip", e, repr(ex)[:100])
            continue
        df = norm(raw)
        df = df[df["expiry"] == e]
        for d in dlist:
            dfd = df[df["day"] == d]
            if dfd.empty:
                continue
            atm0 = int(round(sopen[d] / 50) * 50)
            O, H, L, C = build_day(dfd, atm0)
            s = spot[d]
            i = di[d]
            for ei, en in enumerate(E_LIST):
                atm = int(round(s[en - 1] / 50) * 50)
                ka = (atm - atm0) // 50 + HALF
                for xi, X in enumerate(X_LIST):
                    if X <= en + 1:
                        continue
                    wings = None
                    wc, wp = leg(O, H, C, 0, ka + WING // 50, en, X), leg(O, H, C, 1, ka - WING // 50, en, X)
                    if wc and wp:
                        wings = ((wc[2][-1] - wc[0]) + (wp[2][-1] - wp[0])) * LOT     # long wings, held to exit
                    for oi, off in enumerate(OFF):
                        lc = leg(O, H, C, 0, ka + off // 50, en, X)
                        lp = leg(O, H, C, 1, ka - off // 50, en, X)
                        if not (lc and lp):
                            continue
                        if xi == 0:
                            STRP[i, ei, oi] = lc[0] + lp[0]
                        for si, slp in enumerate(SLP):
                            rc, tc = short_result(*lc, slp)
                            rp, tp = short_result(*lp, slp)
                            base = rc + rp
                            # stop-to-cost: when one leg stops, the other leg's stop moves to its entry price
                            if slp and (tc is not None or tp is not None):
                                if tp is None or (tc is not None and tc <= tp):
                                    rp2, _ = short_result(*lp, slp, move_to_cost_from=tc)
                                    stc = rc + rp2
                                else:
                                    rc2, _ = short_result(*lc, slp, move_to_cost_from=tp)
                                    stc = rc2 + rp
                            else:
                                stc = base
                            for ci, v in enumerate((base, stc)):
                                STR[i, ei, oi, si, xi, ci, 0] = v
                                if wings is not None:
                                    STR[i, ei, oi, si, xi, ci, 1] = v + wings
                for dirn in (0, 1):                                  # 0 = sell CE (bearish view), 1 = sell PE (bullish)
                    for kk in (0, 1):
                        k = ka + (kk if dirn == 0 else -kk)
                        for xj, X in enumerate(S1_X):
                            if X <= en + 1:
                                continue
                            lg = leg(O, H, C, dirn, k, en, X)
                            if not lg:
                                continue
                            for sj, slp in enumerate(S1_SL):
                                S1[i, ei, dirn, kk, sj, xj] = short_result(*lg, slp)[0]
        log(f"{n_e + 1}/{len(by_exp)} {e} days {len(dlist)} t={time.time() - t0:.0f}s")
    np.savez_compressed(OUT / "sell_grid.npz", days=np.array(days), E=E_LIST, OFF=OFF, SLP=SLP, X=X_LIST, WING=WING,
                        S1_SL=S1_SL, S1_X=S1_X, STR=STR, STRP=STRP, S1=S1)
    log("sell grid saved", D, "days", f"{time.time() - t0:.0f}s", "STR filled", float(np.isfinite(STR[..., 0]).mean()))


if __name__ == "__main__":
    main()
