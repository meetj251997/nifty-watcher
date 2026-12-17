import sys, json, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/research/work")
import bt, grid
S = grid.signal_sets()

def run(name, sl, tg, tmax, trail=None):
    kind, args = S[name]
    trades = grid.FN[kind](*args)
    pn, idx = [], []
    for (i, m, call) in trades:
        if m > tmax:
            continue
        p0, fav, adv, pc, ms = bt.path(i, m, call, end=370)
        n = int(np.searchsorted(ms, tmax, side="right"))
        stop = p0 - sl / bt.LOT
        tgt = p0 + tg / bt.LOT if tg else np.inf
        out = None
        best = p0
        for j in range(n):
            if adv[j] <= stop:
                out = (stop - p0) * bt.LOT; break
            if fav[j] >= tgt:
                out = tg; break
            best = max(best, fav[j])
            if trail:  # trail = (start ₹, gap ₹): once up start, stop follows best - gap
                st_, gp = trail
                if (best - p0) * bt.LOT >= st_:
                    stop = max(stop, best - gp / bt.LOT)
        if out is None:
            out = (pc[n - 1] - p0) * bt.LOT
        pn.append(out - bt.COST); idx.append(i)
    pn = np.array(pn); idx = np.array(idx)
    return pn, idx

def report(name, sl, tg, tmax, trail=None):
    pn, idx = run(name, sl, tg, tmax, trail)
    yrs = bt.YEAR[idx]; mon = bt.MONTH[idx]
    m = pd.Series(pn).groupby(mon).sum()
    allm = pd.Series(0.0, index=sorted(set(bt.MONTH)))
    allm.update(m)
    losing = 0; worst_run = 0; run_amt = 0; worst_amt = 0
    for x in pn:
        if x < 0:
            losing += 1; run_amt += x
            worst_run = max(worst_run, losing); worst_amt = min(worst_amt, run_amt)
        else:
            losing = 0; run_amt = 0
    eq = np.cumsum(pn); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()
    y = pd.Series(pn).groupby(yrs).sum().round().astype(int).to_dict()
    recent = pn[yrs >= 2023]
    return {"rule": name, "SL": sl, "TGT": tg or "none", "exit": {330: "2:45", 360: "3:15"}[tmax],
            "trail": trail, "trades": len(pn), "per_month": round(len(pn) / len(allm), 1),
            "win%": round(100 * (pn > 0).mean()), "avg/trade": round(pn.mean()),
            "avg/month": round(allm.mean()), "avg/month 2023+": round(allm[allm.index >= 202301].mean()),
            "pos_months%": round(100 * (allm > 0).mean()), "worst_month": round(allm.min()),
            "max_dd": round(dd), "worst_losing_run": worst_run, "years": y}

if __name__ == "__main__":
    cands = [("FIRST15 40pts ema", 750, None, 330), ("FIRST15 40pts ema", 500, None, 330),
             ("PDHL buf10 from30 until315 twap", 1000, None, 330), ("PDHL buf10 from30 until315 twap", 500, None, 330),
             ("FIRST60 40pts gap", 1000, None, 360), ("FIRST60 40pts gap", 500, None, 360),
             ("MID until315 ema", 1000, None, 360), ("MID until315 ema", 500, None, 360),
             ("TREND@285 80pts none", 750, None, 360), ("FIRST60 40pts none", 1000, None, 330),
             ("ORB30 25-180 until135 ema", 500, 500, 330), ("ORB30 25-180 until135 ema", 500, None, 330)]
    for c in cands:
        r = report(*c)
        print(json.dumps(r, ensure_ascii=False))
