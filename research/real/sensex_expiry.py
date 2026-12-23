"""Out-of-sample check: do the Nifty expiry-day rules work on SENSEX expiry days? (runs on GitHub Actions)

Same rules, no re-tuning, on real 1-minute SENSEX option prices (thetrademarkk/india-index-options-1m):
  2 PM rule : at 14:00 if SENSEX >= 0.5% from today's open, buy 1-ITM (100-pt strikes) that way ~1 minute later;
              no stop, target ₹1,500, sell 60 minutes later. (Also neighbours: entry 13:45/14:15, threshold 0.3/0.7.)
  Straddle  : 9:20 short ATM straddle, 40% stop per leg, other leg's stop to cost after one stops, exit 15:10.
Lot 20 (SENSEX lot until Dec 2026; its notional is about the same as one Nifty lot of 65).
Output: research/real/out/sensex_expiry.csv (one row per expiry day and variant, P&L only).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from real_replay import norm, log, OUT              # noqa: E402
from grid_real import norm_spot                       # noqa: E402

LOT = 20
STEP = 100
NK = 41                     # ATM0 -2000 .. +2000
HALF = NK // 2


def build(dfd, atm0):
    arr = np.full((4, 2, NK, 375), np.nan, dtype=np.float32)
    k = ((dfd["strike"].astype(float) - atm0) / STEP).round().astype(int) + HALF
    ok = (k >= 0) & (k < NK) & (dfd["m"] >= 0) & (dfd["m"] < 375) & dfd["typ"].isin(["CE", "PE"])
    d = dfd[ok]
    t, kk, mm = (d["typ"] == "PE").astype(int).values, k[ok].values, d["m"].values
    for j, c in enumerate(("open", "high", "low", "close")):
        arr[j, t, kk, mm] = d[c].values
    C = pd.DataFrame(arr[3].reshape(-1, 375)).ffill(axis=1).values.reshape(2, NK, 375)
    O = np.where(np.isnan(arr[0]), C, arr[0])
    H = np.where(np.isnan(arr[1]), C, arr[1])
    L = np.where(np.isnan(arr[2]), C, arr[2])
    return O, H, L, C


def buy(O, H, L, C, t, k, e, X, sl_rs, tg_rs, delay=1):
    if not (0 <= k < NK):
        return np.nan, np.nan
    j0 = e + delay - 1
    p0 = C[t, k, j0]
    if not np.isfinite(p0) or p0 <= 0:
        return np.nan, np.nan
    o, h, l, c = (A[t, k, j0 + 1:X + 1] for A in (O, H, L, C))
    if c.size == 0 or not np.isfinite(c[-1]):
        return np.nan, p0
    slv = p0 - sl_rs / LOT if sl_rs else -np.inf
    tgv = p0 + tg_rs / LOT if tg_rs else np.inf
    hs, hg = np.flatnonzero(l <= slv), np.flatnonzero(h >= tgv)
    fs, fg = (hs[0] if hs.size else c.size), (hg[0] if hg.size else c.size)
    if fs == c.size and fg == c.size:
        return (c[-1] - p0) * LOT, p0
    if fs <= fg:
        return (min(slv, o[fs]) - p0) * LOT, p0
    return float(tg_rs), p0


def short_leg(O, H, C, t, k, e, X, slp, cost_from=None):
    p0 = C[t, k, e]
    if not (0 <= k < NK) or not np.isfinite(p0) or p0 <= 0:
        return None, None
    o, h, c = O[t, k, e + 1:X + 1], H[t, k, e + 1:X + 1], C[t, k, e + 1:X + 1]
    lvl = p0 * (1 + slp)
    hit = np.flatnonzero(h >= lvl)
    t1 = hit[0] if hit.size else None
    end, used = (t1, lvl) if t1 is not None else (None, None)
    if cost_from is not None and (t1 is None or t1 > cost_from):
        h2 = np.flatnonzero(h[cost_from + 1:] >= p0)
        if h2.size and (t1 is None or cost_from + 1 + h2[0] < t1):
            end, used = cost_from + 1 + h2[0], p0
    if end is None:
        return (p0 - c[-1]) * LOT, None
    return (p0 - max(used, o[end])) * LOT, end


def main():
    from huggingface_hub import HfApi, hf_hub_download
    t0 = time.time()
    repo = "thetrademarkk/india-index-options-1m"
    files = HfApi().list_repo_files(repo, repo_type="dataset")
    idx = next((f for f in files if f.startswith("index/") and Path(f).stem.upper() == "SENSEX"), None)
    opts = sorted(f for f in files if f.startswith("options/SENSEX/"))
    log("SENSEX index file", idx, "option files", len(opts), opts[:2], opts[-2:])
    if not idx or not opts:
        log("No SENSEX data in this dataset.")
        return
    sp = norm_spot(pd.read_parquet(hf_hub_download(repo, idx, repo_type="dataset", local_dir="/tmp/hfS")))
    spot = {d: g.set_index("m")["close"].reindex(range(375)).ffill().bfill().values for d, g in sp.groupby("day")}
    sopen = {d: g.sort_values("m")["open"].iloc[0] for d, g in sp.groupby("day")}
    rows = []
    for f in opts:
        e = pd.to_datetime(Path(f).stem, errors="coerce")
        if pd.isna(e):
            continue
        e = e.strftime("%Y-%m-%d")
        if e not in spot:
            continue
        df = norm(pd.read_parquet(hf_hub_download(repo, f, repo_type="dataset", local_dir="/tmp/hfS")))
        dfd = df[(df["day"] == e) & (df["expiry"] == e)]
        if dfd.empty:
            continue
        atm0 = int(round(sopen[e] / STEP) * STEP)
        O, H, L, C = build(dfd, atm0)
        s, op = spot[e], sopen[e]
        base = {"date": e}
        for en in (270, 285, 300):                     # 13:45, 14:00, 14:15
            mv = (s[en - 1] - op) / op * 100
            dirn = 0 if mv > 0 else 1
            atm = int(round(s[en - 1] / STEP) * STEP)
            k = (atm - atm0) // STEP + HALF + (-1 if dirn == 0 else 1)
            for delay in (1, 2):
                for X in ("+60", 345, 330):
                    Xm = min(en + int(X[1:]), 360) if isinstance(X, str) else X
                    for sl in (0, 1000):
                        for tg in (1500, 0):
                            p, p0 = buy(O, H, L, C, dirn, k, en, Xm, sl, tg, delay)
                            rows.append({**base, "fam": "2PM", "E": en, "move_pct": round(mv, 4), "delay": delay,
                                         "X": str(X), "SL": sl, "TG": tg, "pnl": p, "p0": p0})
        en, X = 5, 355                                  # 9:20 straddle, exit 15:10
        atm = int(round(s[en - 1] / STEP) * STEP)
        ka = (atm - atm0) // STEP + HALF
        for slp in (0.3, 0.4, 0.5):
            rc, tc = short_leg(O, H, C, 0, ka, en, X, slp)
            rp, tp = short_leg(O, H, C, 1, ka, en, X, slp)
            if rc is None or rp is None:
                continue
            if tc is not None or tp is not None:
                if tp is None or (tc is not None and tc <= tp):
                    rp, _ = short_leg(O, H, C, 1, ka, en, X, slp, cost_from=tc)
                else:
                    rc, _ = short_leg(O, H, C, 0, ka, en, X, slp, cost_from=tp)
            rows.append({**base, "fam": "STR", "E": en, "move_pct": np.nan, "delay": 1, "X": str(X), "SL": slp,
                         "TG": 0, "pnl": rc + rp, "p0": C[0, ka, en] + C[1, ka, en]})
        log(e, f"t={time.time() - t0:.0f}s")
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "sensex_expiry.csv", index=False)
    log("SENSEX expiry days", out["date"].nunique() if len(out) else 0, "rows", len(out))


if __name__ == "__main__":
    main()
