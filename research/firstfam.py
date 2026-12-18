import sys, itertools, numpy as np, pandas as pd
sys.path.insert(0, ".")
import bt, grid
TR, VA, UT = bt.YEAR <= 2022, (bt.YEAR >= 2023) & (bt.YEAR <= 2024), bt.YEAR >= 2025
def sig(nmin, pct, f):
    out = []
    for i in range(bt.N):
        mv = bt.C[i, nmin - 1] - bt.O[i, 0]
        if abs(mv) < bt.O[i, 0] * pct / 100: continue
        call = mv > 0
        if grid.filt_ok(i, nmin // 5 - 1, call, f): out.append((i, nmin, bool(call)))
    return out
def run(tr, sl, tg, tm=330):
    res = []
    for i, m, call in tr:
        p0, fav, adv, pc, ms = bt.path(i, m, call, end=370)
        pnl, xm, _ = bt.exits(p0, fav, adv, pc, ms, sl, tg, tm)
        res.append((i, pnl - bt.COST))
    return res
def stats(res):
    p = np.array([r[1] for r in res]); ix = np.array([r[0] for r in res])
    mon = pd.Series(0.0, index=sorted(set(bt.MONTH))); mon.update(pd.Series(p).groupby(bt.MONTH[ix]).sum())
    eq = np.cumsum(p); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()
    m = lambda mask: mon[[ (k // 100 >= 2025) if mask == "ut" else ((k // 100 <= 2022) if mask == "tr" else (2023 <= k // 100 <= 2024)) for k in mon.index]].mean()
    return {"tpm": len(p) / len(mon), "win": (p > 0).mean(), "mon": mon.mean(), "tr": m("tr"), "va": m("va"), "ut": m("ut"),
            "pos": (mon > 0).mean(), "dd": dd, "worst": mon.min()}
rows = []
for nmin, pct, f in itertools.product([15, 30, 45, 60], [0.2, 0.25, 0.3, 0.4, 0.5], ["none", "ema"]):
    tr = sig(nmin, pct, f)
    if len(tr) < 150: continue
    for sl, tg in itertools.product([500, 750, 1000], [500, 750, 1000, 1500]):
        s = stats(run(tr, sl, tg)); s.update(rule=f"FIRST{nmin} {pct}% {f}", sl=sl, tg=tg); rows.append(s)
d = pd.DataFrame(rows)
pd.set_option("display.width", 250)
cols = ["rule", "sl", "tg", "tpm", "win", "mon", "tr", "va", "ut", "pos", "dd", "worst"]
print("Picked on 2017-22 (top 12), then 2023-24 and untouched 2025-26:")
print(d.sort_values("tr", ascending=False)[cols].head(12).round(2).to_string())
ok = d[(d.tr > 0) & (d.va > 0) & (d.ut > 0)]
print("\nPositive in all three periods, sorted by avg/month (top 12):")
print(ok.sort_values("mon", ascending=False)[cols].head(12).round(2).to_string())
d.to_csv("firstfam.csv", index=False)
