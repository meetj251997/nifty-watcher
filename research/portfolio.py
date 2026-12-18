"""Can several setups together reach ~₹4,000/month at 1 lot with low risk?
Exits chosen on 2017-2022 only, setups accepted only if also positive in 2023-2024, then 2025-2026 is reported untouched."""
import sys, itertools, json, numpy as np, pandas as pd
sys.path.insert(0, ".")
import bt, grid
import adaptive as A

def first_pct():
    return [(i, m, c) for i, m, c, _ in A.SIG]

FAM = {
    "PDHL": [(f"PDHL b{b} s{s} e{e} {f}", lambda b=b, s=s, e=e, f=f: grid.prevday(b, s, e, f))
             for b, s, e, f in itertools.product([0, 10], [15, 30], [225, 315], ["none", "ema", "twap"])],
    "ORB60": [(f"ORB60 b{b} e{e} {f}", lambda b=b, e=e, f=f: grid.orb(60, b, e, f))
              for b, e, f in itertools.product([0, 5], [225, 315], ["none", "ema", "prev", "twap"])],
    "MID": [(f"MID {f}", lambda f=f: grid.orb(0, 5, 315, f, 25, 180, None, "mid")) for f in ["none", "ema", "prev", "twap"]],
    "TREND": [(f"TREND@{a} {p} {f}", lambda a=a, p=p, f=f: grid.trend_pm(a, p, f))
              for a, p, f in itertools.product([225, 285], [40, 80, 120], ["none", "twap"])],
    "FAILBO": [(f"FAILBO {o} e{e}", lambda o=o, e=e: grid.failed_breakout(o, e)) for o, e in itertools.product([15, 30], [135, 225])],
}
EXITS = [(sl, tg, tm) for sl in (500, 750, 1000) for tg in (750, 1000, 1500, None) for tm in (330, 360)]
TRAIN, VAL = (bt.YEAR <= 2022), (bt.YEAR >= 2023) & (bt.YEAR <= 2024)

def trade_list(trades, sl, tg, tm):
    out = []
    for i, m, call in trades:
        if m >= tm: continue
        p0, fav, adv, pc, ms = bt.path(i, m, call, end=370)
        pnl, xm, why = bt.exits(p0, fav, adv, pc, ms, sl, tg, tm)
        out.append((i, m, xm, pnl - bt.COST))
    return out

best = {}
for fam, variants in FAM.items():
    cand = []
    for name, fn in variants:
        tr = fn()
        if len(tr) < 150: continue
        P0 = grid.mats(tr)  # warm path cache
        ex = grid.eval_exits(tr)
        idx = np.array([t[0] for t in tr])
        for (sl, tg, tm), pn in ex.items():
            ok = ~np.isnan(pn); p, ix = pn[ok], idx[ok]
            tr_ = p[TRAIN[ix]]; va = p[VAL[ix]]
            if tr_.size < 100: continue
            cand.append((tr_.mean(), va.mean(), va.size, name, fn, sl, tg, tm))
    cand.sort(key=lambda x: -x[0])
    top = cand[0]
    best[fam] = top
    print(f"{fam:7s} best on 2017-22: {top[3]} SL{top[5]} T{top[6]} exit{top[7]} | train avg ₹{top[0]:.0f} | 2023-24 avg ₹{top[1]:.0f} (n={top[2]})")

accepted = {f: b for f, b in best.items() if b[1] > 0}
print("accepted (positive in 2023-24 too):", list(accepted))

# combine: FIRST15 (₹750/₹750) + accepted setups; one position at a time, max 3 trades a day
legs = [("FIRST15", trade_list(first_pct(), 750, 750, 330))]
for fam, (_, _, _, name, fn, sl, tg, tm) in accepted.items():
    legs.append((fam, trade_list(fn(), sl, tg, tm)))
def combine(legs, maxday=3):
    allt = sorted([(i, m, xm, p, fam) for fam, L in legs for (i, m, xm, p) in L])
    out, busy_until, count = [], {}, {}
    for i, m, xm, p, fam in allt:
        if m <= busy_until.get(i, -1) or count.get(i, 0) >= maxday: continue
        out.append((i, p, fam)); busy_until[i] = xm; count[i] = count.get(i, 0) + 1
    return out
def report(label, rows):
    p = np.array([r[1] for r in rows]); ix = np.array([r[0] for r in rows])
    mon = pd.Series(0.0, index=sorted(set(bt.MONTH))); mon.update(pd.Series(p).groupby(bt.MONTH[ix]).sum())
    eq = np.cumsum(p); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()
    y = pd.Series(p).groupby(bt.YEAR[ix]).sum().round().astype(int).to_dict()
    late = mon[mon.index >= 202501]
    print(f"{label}: trades/month {len(p)/len(mon):.1f} | wins {100*(p>0).mean():.0f}% | avg ₹/month {mon.mean():,.0f} | "
          f"2025-26 (untouched) ₹/month {late.mean():,.0f} | months>0 {100*(mon>0).mean():.0f}% | worst month ₹{mon.min():,.0f} | worst drop ₹{dd:,.0f}")
    print("   years:", y)
report("FIRST15 only", [(i, p, "F") for i, m, xm, p in legs[0][1]])
for fam, L in legs[1:]:
    report(f"{fam} only", [(i, p, fam) for i, m, xm, p in L])
report("COMBINED (max 3/day, one at a time)", combine(legs))

print("\n--- extra checks ---")
pd_fn = lambda: grid.prevday(10, 30, 315, "none")
for sl, tg, tm in ((750, 750, 330), (750, 1000, 330), (750, None, 360)):
    report(f"PDHL SL{sl} T{tg}", [(i, p, "P") for i, m, xm, p in trade_list(pd_fn(), sl, tg, tm)])
report("FIRST15 + PDHL(no target)", combine([legs[0], ("PDHL", trade_list(pd_fn(), 750, None, 360))]))
report("FIRST15 + PDHL(₹750/₹750)", combine([legs[0], ("PDHL", trade_list(pd_fn(), 750, 750, 330))]))
