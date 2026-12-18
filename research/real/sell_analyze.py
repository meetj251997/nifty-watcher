"""Search the option-selling grid. Pick on 2021-05..2024-12 only; report 2025-26 untouched.
Selection (fixed in advance): n >= 60 in 2021-22 and in 2023-24, average > 0 in both, t >= 2.5 over 2021-24,
and the neighbouring stop % and entry times also positive over 2021-24."""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/home/claude/research/work")
import bt

Z = np.load("/home/claude/nifty-watcher/research/real/out/sell_grid.npz")
gdays = [str(d) for d in Z["days"]]
rows = [bt.DI.get(pd.Timestamp(d).date()) for d in gdays]
gi = np.array([k for k, r in enumerate(rows) if r is not None])
si = np.array([rows[k] for k in gi])
days = np.array(gdays)[gi]
period = np.where(days < "2023-01-01", 0, np.where(days < "2025-01-01", 1, 2))
E = list(Z["E"]); OFF = list(Z["OFF"]); SLP = list(Z["SLP"]); X = list(Z["X"]); S1_SL = list(Z["S1_SL"]); S1_X = list(Z["S1_X"])
STR = Z["STR"][gi]; S1 = Z["S1"][gi]; STRP = Z["STRP"][gi]
is_exp = bt.IS_EXP[si].astype(bool)
rv = bt.rv20[si]; rmed = np.nanmedian(rv)
DAYF = {"all": np.ones(len(days), bool), "exp": is_exp, "nonexp": ~is_exp, "lowvol": rv < rmed, "highvol": rv >= rmed}
O0 = bt.O[si, 0]


def ev(p):
    out = {}
    for k in (0, 1, 2):
        x = p[(period == k) & np.isfinite(p)]
        out[f"n{k}"], out[f"avg{k}"] = x.size, (x.mean() if x.size else np.nan)
    x = p[(period <= 1) & np.isfinite(p)]
    out["avg01"] = x.mean() if x.size else np.nan
    out["t01"] = x.mean() / (x.std(ddof=1) / np.sqrt(x.size)) if x.size > 2 and x.std() > 0 else np.nan
    return out


res = []
for ei in range(len(E)):
    for oi in range(len(OFF)):
        for s_i in range(len(SLP)):
            for xi in range(len(X)):
                for ci in (0, 1):
                    for wi in (0, 1):
                        v = STR[:, ei, oi, s_i, xi, ci, wi] - (360 if wi else 180)
                        for dn, dm in DAYF.items():
                            r = ev(np.where(dm, v, np.nan))
                            r.update(fam="STR", E=E[ei], ei=ei, off=OFF[oi], SL=SLP[s_i], si_=s_i, X=X[xi], stc=ci, wings=wi, day=dn,
                                     th=np.nan, mode="-")
                            res.append(r)
for ei in range(len(E)):
    mv = (bt.C[si, E[ei] - 1] - O0) / O0 * 100
    for mode in ("mom", "rev"):
        bull = (mv > 0) if mode == "mom" else (mv < 0)        # bullish view -> sell PE (dir 1)
        for th in (0.0, 0.2, 0.4, 0.6):
            m = np.abs(mv) >= th
            for kk in (0, 1):
                for s_j in range(len(S1_SL)):
                    for xj in range(len(S1_X)):
                        v = np.where(bull, S1[:, ei, 1, kk, s_j, xj], S1[:, ei, 0, kk, s_j, xj]) - 90
                        for dn, dm in DAYF.items():
                            r = ev(np.where(m & dm, v, np.nan))
                            r.update(fam="SELL1", E=E[ei], ei=ei, off=kk * 50, SL=S1_SL[s_j], si_=s_j, X=S1_X[xj], stc=0, wings=0,
                                     day=dn, th=th, mode=mode)
                            res.append(r)
R = pd.DataFrame(res)
R.to_csv("/home/claude/research/work/sell_all.csv", index=False)
print("rules", len(R), R.fam.value_counts().to_dict())
print("share positive 2021-24:", round(float((R.avg01 > 0).mean()), 3), "| share positive 2025-26:", round(float((R.avg2 > 0).mean()), 3))

ok = R[(R.n0 >= 60) & (R.n1 >= 60) & (R.avg0 > 0) & (R.avg1 > 0) & (R.t01 >= 2.5)].copy()
key = ["fam", "off", "X", "stc", "wings", "day", "mode", "th"]
look = R.set_index(key + ["ei", "si_"])["avg01"]
def nb(r):
    for de, ds in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        k = tuple(r[c] for c in key) + (r.ei + de, r.si_ + ds)
        if k in look.index and not (look.loc[k] > 0):
            return False
    return True
ok["nb"] = ok.apply(nb, axis=1)
print("pass 2021-24 rules:", len(ok), "| with stable neighbours:", int(ok.nb.sum()))
ok = ok[ok.nb]
pd.set_option("display.width", 260)
cols = ["fam", "E", "off", "SL", "X", "stc", "wings", "day", "mode", "th", "n0", "avg0", "n1", "avg1", "t01", "n2", "avg2"]
print(ok.sort_values("t01", ascending=False)[cols].head(40).round(2).to_string(index=False))
if len(ok):
    print("\nsurvivors positive in 2025-26:", round(float((ok.avg2 > 0).mean()), 2), "median ₹", round(float(ok.avg2.median()), 1))
