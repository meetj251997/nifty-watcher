"""Model-free check: the same rules in plain Nifty points (stop in points, hold to the exit time)."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/research/work")
import bt, grid
S = grid.signal_sets()
def pts(trades, stop, tmax):
    out, idx = [], []
    for i, m, call in trades:
        if m > tmax: continue
        e = bt.O[i, m]
        hi, lo, cl = bt.H[i, m:tmax + 1], bt.L[i, m:tmax + 1], bt.C[i, m:tmax + 1]
        adv = (e - lo) if call else (hi - e)
        a = np.flatnonzero(adv >= stop)
        r = -stop if a.size else ((cl[-1] - e) if call else (e - cl[-1]))
        out.append(r); idx.append(i)
    return np.array(out), np.array(idx)
for name, tmax in [("FIRST15 40pts ema", 330), ("PDHL buf10 from30 until315 twap", 330), ("FIRST60 40pts gap", 360),
                   ("TREND@285 80pts none", 360), ("ORB30 25-180 until135 ema", 330)]:
    tr = grid.FN[S[name][0]](*S[name][1])
    for stop in (15, 25, 40):
        p, idx = pts(tr, stop, tmax)
        y = pd.Series(p).groupby(bt.YEAR[idx]).mean().round(1)
        print(f"{name:34s} stop{stop:3d} trades {len(p):5d} avg {p.mean():6.1f} pts  (cost ≈ 2.3 pts)  "
              f"t={p.mean() / p.std() * np.sqrt(len(p)):4.1f}  2023+: {p[bt.YEAR[idx] >= 2023].mean():5.1f}  "
              f"years>0: {(y > 2.3).mean():.0%}")
