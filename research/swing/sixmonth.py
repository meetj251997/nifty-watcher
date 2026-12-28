"""How often did a 6-month (126 trading day) hold make >=10%, or lose? Yahoo adjusted daily closes, monthly start dates."""
import numpy as np, pandas as pd, yfinance as yf
src = open("research/swing/swing.py").read(); ns = {"__file__": "research/swing/swing.py"}
exec(src[:src.rindex("main()")], ns)
O, H, L, C, bad = ns["load"](); ETF, STK = ns["ETF"], ns["STK"]
r = C.pct_change(fill_method=None).where(~bad).fillna(0); I = (1 + r).cumprod().where(C.notna().cummax())
F = (I.shift(-126) / I - 1) * 100; F = F[F.index >= "2010-01-01"].iloc[::21]
def s(n, x):
    x = np.asarray(x, float).ravel(); x = x[np.isfinite(x)]
    print(f"{n:28s} n {len(x):5d} >=10%: {100*(x>=10).mean():3.0f}% loss: {100*(x<0).mean():3.0f}% loss>=10%: {100*(x<=-10).mean():3.0f}% median {np.median(x):+.1f}% worst {x.min():+.0f}%")
for lab, M in (("2010-26", F), ("2019-26", F[F.index >= "2019"])):
    print(lab)
    for e in ("NIFTYBEES", "GOLDBEES", "JUNIORBEES"): s(e, M[e])
    s("one random large stock", M[STK]); s("50/50 Nifty+gold", M[["NIFTYBEES", "GOLDBEES"]].mean(axis=1, skipna=False))
    mom = (I / I.shift(126) - 1)[STK].reindex(M.index); top = mom.rank(axis=1, ascending=False) <= 5
    s("top-5 by 6m momentum, basket", M[STK].where(top).mean(axis=1))
