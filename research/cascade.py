import sys, itertools, numpy as np, pandas as pd
sys.path.insert(0, ".")
import bt, grid, firstfam as F
d = pd.read_csv("firstfam.csv")
print("Best FIRST30/45/60 versions positive in all 3 periods:")
ok = d[(d.tr > 0) & (d.va > 0) & (d.ut > 0) & (~d.rule.str.startswith("FIRST15"))]
print(ok.sort_values("mon", ascending=False)[["rule", "sl", "tg", "tpm", "win", "mon", "tr", "va", "ut", "pos", "dd"]].head(6).round(2).to_string())
def cascade(levels, sl=750, tg=750):
    taken = {}
    for nmin, pct, f in levels:                 # earlier checkpoint wins; max one trade a day
        for i, m, call in F.sig(nmin, pct, f):
            if i not in taken: taken[i] = (i, m, call)
    return F.stats(F.run(sorted(taken.values()), sl, tg))
cols = ["tpm", "win", "mon", "tr", "va", "ut", "pos", "dd", "worst"]
base = [(15, 0.3, "ema")]
print("\nFIRST15 alone:", {k: round(v, 2) for k, v in cascade(base).items() if k in cols})
for extra in ([(30, 0.4, "ema")], [(30, 0.5, "ema")], [(45, 0.5, "ema")], [(60, 0.5, "ema")], [(60, 0.6, "ema")],
              [(30, 0.5, "ema"), (60, 0.6, "ema")]):
    print("+", extra, {k: round(v, 2) for k, v in cascade(base + extra).items() if k in cols})
