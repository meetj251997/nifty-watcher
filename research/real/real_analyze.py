"""Compare live rules on REAL option prices (runner output) vs the premium model, plus sensitivities."""
import glob, sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/home/claude/research/work")
import bt

COST = 90.0
R = "/home/claude/nifty-watcher/research/real"
cand = pd.read_csv(f"{R}/candidates.csv", dtype={"date": str, "expiry": str})
src = sys.argv[1] if len(sys.argv) > 1 else "A"
files = sorted(glob.glob(f"{R}/out/trades_{src}*.csv"))
tr = pd.concat([pd.read_csv(f) for f in files]) if files else pd.DataFrame()
cov = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f"{R}/out/coverage_{src}*.csv"))])
print("files", [f.split('/')[-1] for f in files], "trade rows", len(tr))
c = cand.set_index("id")

def live(rule):
    if rule == "AM":
        return c[(c.rule == "AM") & (c.move_pct.abs() >= 0.3) & (c.ema_ok == 1)].index
    return c[(c.rule == "PM") & (c.move_pct.abs() >= 0.8)].index

def pick(ids, kind="itm", fill="o", sl=750, tg=750, tm=330):
    t = tr[(tr.id.isin(ids)) & (tr.kind == kind) & (tr.fill == fill) & (tr.sl == sl) & (tr.tg == tg) & (tr.tmax == tm)]
    t = t.drop_duplicates("id").set_index("id")
    return (t.gross - COST).rename("pnl").to_frame().join(c[["date"]])

def model(ids, sl, tg, tm):
    out = {}
    for i in ids:
        x = c.loc[i]
        di = bt.DI[pd.Timestamp(x.date).date()]
        p0, fav, adv, pc, ms = bt.path(di, int(x.entry_min), bool(x.call), end=370)
        pnl, _, _ = bt.exits(p0, fav, adv, pc, ms, sl, tg if tg else None, tm)
        out[i] = pnl - COST
    return pd.Series(out, name="model")

def summary(p, label, months_span=None):
    if p.empty:
        print(f"{label:46s} no trades"); return
    p = p.sort_values("date")
    mon = p.groupby(p.date.str[:7]).pnl.sum()
    if months_span is not None:
        mon = mon.reindex(months_span, fill_value=0.0)
    eq = p.pnl.cumsum(); dd = (eq - np.maximum.accumulate(np.r_[0, eq.values])[1:]).min()
    yr = p.groupby(p.date.str[:4]).pnl.sum().round(0).astype(int).to_dict()
    print(f"{label:46s} n {len(p):4d} win {100*(p.pnl>0).mean():3.0f}% avg ₹{p.pnl.mean():5.0f} ₹/mo {mon.mean():6.0f} "
          f"months>0 {100*(mon>0).mean():3.0f}% drop ₹{dd:,.0f} | {yr}")
    return mon

if __name__ == "__main__":
    ok = cov[cov.ok == 1]
    print("coverage: candidates with a real price (itm):", ok[ok.kind == "itm"].id.nunique(), "of", len(cand))
    if "expiry_used" in cov:
        mm = cov[(cov.ok == 1) & (cov.expiry_used != cov.expiry_mine)]
        print("expiry differs from my calendar:", mm.id.nunique(), mm[["expiry_used", "expiry_mine"]].drop_duplicates().head(8).to_dict("records"))
    first, last = tr.merge(c[["date"]], left_on="id", right_index=True).date.agg(["min", "max"])
    span = pd.period_range(first[:7], last[:7], freq="M").astype(str)
    print("real data span", first, "→", last, len(span), "months\n")
    for rule, (sl, tg, tm) in (("AM", (750, 750, 330)), ("PM", (500, 0, 360))):
        ids = live(rule)
        real = pick(ids, "itm", "o", sl, tg, tm)
        mdl = model(real.index, sl, tg, tm)
        both = real.join(mdl)
        print(f"== {rule} live rule ({len(ids)} signals, {len(real)} with real prices)")
        summary(real, "REAL prices", span)
        summary(both.assign(pnl=both.model)[["pnl", "date"]], "MODEL prices, same trades", span)
        print(f"   per-trade correlation real vs model {both.pnl.corr(both.model):.2f}; same sign {100*(np.sign(both.pnl)==np.sign(both.model)).mean():.0f}%;"
              f" avg gap real-model ₹{(both.pnl-both.model).mean():.0f}")
        summary(pick(ids, "itm", "c", sl, tg, tm), "REAL, bought 1 minute late", span)
        summary(pick(ids, "atm", "o", sl, tg, tm), "REAL, ATM instead of 1-ITM", span)
        print()
