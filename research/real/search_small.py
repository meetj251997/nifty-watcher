"""Rule search on the REAL-price P&L grid. Pick on 2021-05..2024-12 (train + validate), report 2025-26 untouched.

Selection is fixed BEFORE looking at 2025-26:
  n >= 30 in train (2021-22) and in validate (2023-24); average net > 0 in both; t-stat over 2021-24 >= 2.5;
  and the rule's neighbours (next threshold up/down, same everything else) must also be positive over 2021-24.
"""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/home/claude/research/work")
import bt

G = np.load("/home/claude/nifty-watcher/research/real/out/" + __import__("os").environ.get("GRID","grid.npz") + "")
gdays = [str(d) for d in G["days"]]
E_LIST = list(G["E"]); X = list(G["X"])
COST = {"BUY": 90.0, "SPR": 180.0, "FLY": 360.0}

# ---- align my spot features to grid days
rows = [bt.DI.get(pd.Timestamp(d).date()) for d in gdays]
keep = np.array([r is not None for r in rows])
gi = np.flatnonzero(keep)
si = np.array([rows[k] for k in gi])
days = np.array(gdays)[gi]
yr = np.array([d[:4] for d in days]).astype(int)
mon = np.array([d[:7] for d in days])
period = np.where(days < "2023-01-01", 0, np.where(days < "2025-01-01", 1, 2))      # 0 train, 1 validate, 2 test
is_exp = bt.IS_EXP[si].astype(bool)
rv = bt.rv20[si]
rv_med = np.nanmedian(rv)
O0 = bt.O[si, 0]
pc = bt.prev_close[si]
print("days", len(days), "train/val/test", np.bincount(period))

def move(ei, ref):
    e = E_LIST[ei]
    base = O0 if ref == "open" else pc
    return (bt.C[si, e - 1] - base) / O0 * 100

DAYF = {"all": np.ones(len(days), bool), "exp": is_exp, "nonexp": ~is_exp,
        "lowvol": rv < rv_med, "highvol": rv >= rv_med}

def evaluate(pnl):
    """pnl: per-day net (NaN = no trade). -> dict of stats by period."""
    out = {}
    for p in (0, 1, 2):
        x = pnl[(period == p) & np.isfinite(pnl)]
        out[f"n{p}"] = x.size
        out[f"avg{p}"] = x.mean() if x.size else np.nan
    x = pnl[(period <= 1) & np.isfinite(pnl)]
    out["t01"] = x.mean() / (x.std(ddof=1) / np.sqrt(x.size)) if x.size > 2 and x.std() > 0 else np.nan
    out["avg01"] = x.mean() if x.size else np.nan
    return out

TH = [0.1, 0.2, 0.3, 0.5, 0.7, 1.0]
res = []
for kind, arr, sls, tgs in (("BUY", G["BUY"][gi], list(G["BUY_SL"]), list(G["BUY_TG"])),
                            ("SPR", G["SPR"][gi], list(G["SP_SL"]), list(G["SP_TG"]))):
    for ei in range(len(E_LIST)):
        for ref in ("open", "prev"):
            mv = move(ei, ref)
            for mode in ("mom", "rev"):
                up = (mv > 0) if mode == "mom" else (mv < 0)
                for ti, th in enumerate(TH):
                    sig = np.abs(mv) >= th
                    for dfn, dmask in DAYF.items():
                        m = sig & dmask
                        if m.sum() < 60:
                            continue
                        for xi in range(len(X)):
                            for s_i, sl in enumerate(sls):
                                for g_i, tg in enumerate(tgs):
                                    v = np.where(up, arr[:, ei, 0, xi, s_i, g_i], arr[:, ei, 1, xi, s_i, g_i]) - COST[kind]
                                    pnl = np.where(m, v, np.nan)
                                    r = evaluate(pnl)
                                    r.update(kind=kind, E=E_LIST[ei], ref=ref, mode=mode, th=th, ti=ti, day=dfn,
                                             X=X[xi], SL=sl, TG=tg)
                                    res.append(r)
# iron flies: no direction; filters = day type, and optionally a quiet morning (|move from open| < q)
F = G["FLY"][gi]
for fi, e in enumerate(G["FLY_E"]):
    ei = E_LIST.index(e)
    mv = np.abs(move(ei, "open"))
    for wi, w in enumerate(G["FLY_W"]):
        for dfn, dmask in DAYF.items():
            for q in (99, 0.4, 0.2):
                m = dmask & (mv < q)
                if m.sum() < 60:
                    continue
                for xi, xx in enumerate(G["FLY_X"]):
                    for s_i, sl in enumerate(G["FLY_SL"]):
                        for g_i, tg in enumerate(G["FLY_TG"]):
                            pnl = np.where(m, F[:, fi, wi, xi, s_i, g_i] - COST["FLY"], np.nan)
                            r = evaluate(pnl)
                            r.update(kind=f"FLY{w}", E=e, ref="-", mode="quiet<" + str(q), th=q, ti=-1, day=dfn,
                                     X=str(xx), SL=sl, TG=tg)
                            res.append(r)

R = pd.DataFrame(res)
R.to_csv("/home/claude/research/work/search_small_all.csv", index=False)
print("rules tested", len(R), R.kind.value_counts().to_dict())

ok = R[(R.n0 >= 30) & (R.n1 >= 30) & (R.avg0 > 0) & (R.avg1 > 0) & (R.t01 >= 2.5)].copy()
print("pass train+validate (t>=2.5):", len(ok), ok.kind.value_counts().to_dict())

# neighbour check for threshold rules
key = ["kind", "E", "ref", "mode", "day", "X", "SL", "TG"]
idx = R.set_index(key + ["ti"])["avg01"]
def neighbours_ok(r):
    if r.ti < 0:
        return True
    for t in (r.ti - 1, r.ti + 1):
        k = tuple(r[c] for c in key) + (t,)
        if k in idx.index and not (idx.loc[k] > 0):
            return False
    return True
ok["nb"] = ok.apply(neighbours_ok, axis=1)
ok = ok[ok.nb]
print("…and neighbours positive:", len(ok))
cols = ["kind", "E", "ref", "mode", "th", "day", "X", "SL", "TG", "n0", "avg0", "n1", "avg1", "t01", "n2", "avg2"]
pd.set_option("display.width", 250)
print(ok.sort_values("t01", ascending=False)[cols].head(40).round(1).to_string(index=False))
if len(ok):
    print("\nHONESTY CHECK on 2025-26 for all survivors: share with avg2 > 0 =",
          round(float((ok.avg2 > 0).mean()), 2), "| median avg2 ₹", round(float(ok.avg2.median()), 1))
# baseline: how often does a random rule pass? (all rules) share positive in test
print("all rules: share positive 2021-24", round(float((R.avg01 > 0).mean()), 3), "share positive 2025-26", round(float((R.avg2 > 0).mean()), 3))
