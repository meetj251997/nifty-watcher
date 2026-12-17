"""Same signals as the options study, traded as 5x intraday equity (₹20k margin -> ₹1,00,000 exposure).
Nifty 1-min is used as a stand-in for a basket of large bluechips."""
import sys, json, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/research/work")
import bt, grid
S = grid.signal_sets()
EXPO, COST = 100_000, 110.0   # Groww intraday: ~₹83 charges on ₹1L round trip + ~₹25 spread/slippage

def run(trades, sl_rs, tg_rs, tmax):
    pn, idx = [], []
    for (i, m, call) in trades:
        if m > tmax: continue
        e = bt.O[i, m]
        hi, lo, cl = bt.H[i, m:tmax + 1], bt.L[i, m:tmax + 1], bt.C[i, m:tmax + 1]
        fav = (hi / e - 1) if call else (1 - lo / e)
        adv = (lo / e - 1) if call else (1 - hi / e)
        sl, tg = -sl_rs / EXPO, (tg_rs / EXPO if tg_rs else np.inf)
        a = np.flatnonzero(adv <= sl); g = np.flatnonzero(fav >= tg)
        fa = a[0] if a.size else 10**6; fg = g[0] if g.size else 10**6
        if fa == fg == 10**6:
            r = (cl[-1] / e - 1) * (1 if call else -1) * EXPO
        elif fa <= fg:
            r = -sl_rs
        else:
            r = tg_rs
        pn.append(r - COST); idx.append(i)
    return np.array(pn), np.array(idx)

def show(label, pn, idx):
    mon = pd.Series(pn).groupby(bt.MONTH[idx]).sum()
    allm = pd.Series(0.0, index=sorted(set(bt.MONTH))); allm.update(mon)
    eq = np.cumsum(pn); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()
    y = pd.Series(pn).groupby(bt.YEAR[idx]).sum().round().astype(int).to_dict()
    print(json.dumps({"rule": label, "trades": len(pn), "win%": round(100 * (pn > 0).mean()), "avg": round(pn.mean()),
                      "avg/month": round(allm.mean()), "max_dd": round(dd), "years": y}, ensure_ascii=False))

# 1) Meet's idea: trade every day for +₹500 / -₹500 on ₹1L exposure, entry after the opening range breakout
for name in ["ORB30 buf5 until135 none", "ORB15 buf5 until135 none", "ORB30 25-180 until135 ema"]:
    tr = grid.FN[S[name][0]](*S[name][1])
    show(f"EQUITY 5x {name} +500/-500", *run(tr, 500, 500, 360))
# 2) the best option rules, as 5x equity with the same ₹ risk and no target
for name, sl in [("FIRST15 40pts ema", 750), ("PDHL buf10 from30 until315 twap", 1000), ("FIRST60 40pts gap", 500)]:
    tr = grid.FN[S[name][0]](*S[name][1])
    show(f"EQUITY 5x {name} SL{sl} no target", *run(tr, sl, None, 360))
    show(f"EQUITY 5x {name} SL{sl} +500", *run(tr, sl, 500, 360))
# 3) every day, 9:30 direction of the first 15 minutes, ±500
tr = [(i, 15, bool(bt.C[i, 14] > bt.O[i, 0])) for i in range(bt.N)]
show("EQUITY 5x every day, follow first 15 min, +500/-500", *run(tr, 500, 500, 360))
