"""Focused check of the one rule family that survived the real-price search: EXPIRY-DAY afternoon momentum.

On expiry days only, for many entry times around 2 PM, both directions, 1-ITM and ATM, fills 1 and 2 minutes late,
compute ₹ P&L (1 lot, before costs) for each exit plan. Runs on BOTH data sources so the result can be checked
on independent prices:  A = thetrademarkk (2021-2026), B = rissin/Upstox (Oct 2024-2026).
Output: research/real/out/expiry_{A,B}.npz  (P&L numbers only).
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

E_LIST = [195, 225, 240, 255, 270, 285, 300, 315]            # 12:30 13:00 13:15 13:30 13:45 14:00 14:15 14:30
X_LIST = ["+30", "+45", "+60", 330, 345, 360]                # relative, or 14:45 / 15:00 / 15:15
SL_LIST = [0, 1000, 2000, 3000]
TG_LIST = [0, 1000, 1500, 2000]
DELAY = [1, 2]                                               # minutes after the signal minute


def plans(O, H, L, C, t, k, e, delay):
    out = np.full((len(X_LIST), len(SL_LIST), len(TG_LIST)), np.nan, dtype=np.float32)
    if not (0 <= k < NK):
        return out, np.nan
    j0 = e + delay - 1                                       # delay 1 -> close of bar e
    if j0 >= 375 or not np.isfinite(C[t, k, j0]) or C[t, k, j0] <= 0:
        return out, np.nan
    p0 = float(C[t, k, j0])
    for xi, x in enumerate(X_LIST):
        X = min(e + int(x[1:]), 360) if isinstance(x, str) else x
        if X <= j0:
            continue
        o, h, l, c = O[t, k, j0 + 1:X + 1], H[t, k, j0 + 1:X + 1], L[t, k, j0 + 1:X + 1], C[t, k, j0 + 1:X + 1]
        n = len(c)
        if not np.isfinite(c[-1]):
            continue
        for si, sl in enumerate(SL_LIST):
            slv = p0 - sl / LOT if sl else -np.inf
            hs = np.flatnonzero(l <= slv)
            fs = hs[0] if hs.size else n
            for gi, tg in enumerate(TG_LIST):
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
    return out, p0


def run(day_frames, spot, sopen, tag):
    days = sorted(day_frames)
    D = len(days)
    P = np.full((D, len(E_LIST), 2, 2, len(DELAY), len(X_LIST), len(SL_LIST), len(TG_LIST)), np.nan, dtype=np.float32)
    P0 = np.full((D, len(E_LIST), 2, 2), np.nan, dtype=np.float32)   # [day, E, dir, strike kind 0=itm 1=atm]
    for i, d in enumerate(days):
        atm0 = int(round(sopen[d] / 50) * 50)
        O, H, L, C = build_day(day_frames[d], atm0)
        s = spot[d]
        for ei, e in enumerate(E_LIST):
            atm = int(round(s[e - 1] / 50) * 50)
            ka = (atm - atm0) // 50 + HALF
            for dirn in (0, 1):
                for kk, k in enumerate(((ka - 1) if dirn == 0 else (ka + 1), ka)):
                    for di_, dl in enumerate(DELAY):
                        P[i, ei, dirn, kk, di_], p0 = plans(O, H, L, C, dirn, k, e, dl)
                        if di_ == 0:
                            P0[i, ei, dirn, kk] = p0
    np.savez_compressed(OUT / f"expiry_{tag}.npz", days=np.array(days), E=E_LIST, X=np.array([str(x) for x in X_LIST]),
                        SL=SL_LIST, TG=TG_LIST, DELAY=DELAY, P=P, P0=P0)
    log(tag, "expiry days", D, "filled", float(np.isfinite(P).mean()))


def main(which):
    from huggingface_hub import HfApi, hf_hub_download
    t0 = time.time()
    repo = "thetrademarkk/india-index-options-1m"
    files = HfApi().list_repo_files(repo, repo_type="dataset")
    idx_file = next(f for f in files if f.startswith("index/") and Path(f).stem.upper() == "NIFTY")
    sp = norm_spot(pd.read_parquet(hf_hub_download(repo, idx_file, repo_type="dataset", local_dir="/tmp/hfA")))
    spot = {d: g.set_index("m")["close"].reindex(range(375)).ffill().bfill().values for d, g in sp.groupby("day")}
    sopen = {d: g.sort_values("m")["open"].iloc[0] for d, g in sp.groupby("day")}
    if "A" in which:
        exps = sorted(pd.to_datetime(Path(f).stem).strftime("%Y-%m-%d") for f in files if f.startswith("options/NIFTY/"))
        frames = {}
        for e in exps:
            if e not in spot:
                continue
            raw = pd.read_parquet(hf_hub_download(repo, f"options/NIFTY/{e}.parquet", repo_type="dataset", local_dir="/tmp/hfA"))
            df = norm(raw)
            dfd = df[(df["day"] == e) & (df["expiry"] == e)]
            if not dfd.empty:
                frames[e] = dfd
        log("A expiry days loaded", len(frames), f"{time.time() - t0:.0f}s")
        run(frames, spot, sopen, "A")
    if "B" in which:
        import pyarrow.dataset as ds
        repo_b = "rissin/nse-options-intraday"
        frames = {}
        for year in ("2024", "2025", "2026"):
            try:
                p = hf_hub_download(repo_b, f"upstox_intraday/NIFTY/NIFTY_{year}.parquet", repo_type="dataset", local_dir="/tmp/hfB")
            except Exception as ex:                                    # noqa: BLE001
                log("B missing", year, repr(ex)[:100])
                continue
            import pyarrow as pa
            import pyarrow.compute as pc
            parts = []
            for b in ds.dataset(p).to_batches(batch_size=2_000_000):
                dcol = pc.utf8_slice_codeunits(pc.cast(b.column("date"), pa.string()), 0, 10)
                ecol = pc.utf8_slice_codeunits(pc.cast(b.column("expiry"), pa.string()), 0, 10)
                parts.append(b.filter(pc.equal(dcol, ecol)).to_pandas())
            df = norm(pd.concat(parts))
            for d, g in df.groupby("day"):
                if d in spot and (g["expiry"] == d).any():
                    frames[d] = g[g["expiry"] == d]
            log("B", year, "expiry days so far", len(frames))
        run(frames, spot, sopen, "B")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "AB")
