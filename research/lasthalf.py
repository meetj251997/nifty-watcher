import sys, itertools, numpy as np, pandas as pd
sys.path.insert(0, ".")
import bt, patterns as P
rows = []
for at, pct in itertools.product((345, 350), (0.4, 0.5, 0.6, 0.8, 1.0)):
    sig = P.lasthalf(at, pct)
    for sl, tg, tm in itertools.product((500, 750, 1000), (None, 1500, 2000), (365, 370)):
        s = P.stats(P.run(sig, sl, tg, tm)); s.update(at=at, pct=pct, sl=sl, tg=tg or 0, tm=tm); rows.append(s)
d = pd.DataFrame(rows)
pd.set_option("display.width", 250)
cols = ["at", "pct", "sl", "tg", "tm", "tpm", "win", "avg", "mon", "tr", "va", "ut", "pos", "dd"]
print("Top 10 picked on 2017-22:"); print(d.sort_values("tr", ascending=False)[cols].head(10).round(2).to_string())
ok = d[(d.tr > 0) & (d.va > 0) & (d.ut > 0)]
print(f"\n{len(ok)} of {len(d)} versions positive in all 3 periods. Smallest drops among them:")
print(ok.sort_values("dd", ascending=False)[cols].head(10).round(2).to_string())
# model-free check in Nifty points: enter 3:00, exit 3:25, 20-point stop
for pct in (0.4, 0.6, 1.0):
    p = []
    for i, m, call in P.lasthalf(345, pct):
        e = bt.O[i, m]; hi, lo, cl = bt.H[i, m:371], bt.L[i, m:371], bt.C[i, m:371]
        adv = (e - lo) if call else (hi - e); a = np.flatnonzero(adv >= 20)
        p.append(-20 if a.size else ((cl[-1] - e) if call else (e - cl[-1])))
    p = np.array(p)
    print(f"points check ≥{pct}%: avg {p.mean():.1f} pts (cost ≈ 2.3), t={p.mean() / p.std() * np.sqrt(len(p)):.1f}, n={len(p)}")
