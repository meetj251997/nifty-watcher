import sys, numpy as np, pandas as pd
sys.path.insert(0, ".")
import bt, patterns as P
def show(label, res): return P.show(label, res)
for pct in (0.6, 0.8):
    sig = P.lasthalf(345, pct)
    for tm, lab in ((355, "3:10"), (360, "3:15"), (365, "3:20")):
        show(f"3:00 entry ≥{pct}% SL500 no target, exit {lab}", P.run(sig, 500, None, tm))
    show(f"   ≥{pct}% exit 3:15, NOT expiry days", P.run([t for t in sig if not bt.IS_EXP[t[0]]], 500, None, 360))
    show(f"   ≥{pct}% exit 3:15, ONLY expiry days", P.run([t for t in sig if bt.IS_EXP[t[0]]], 500, None, 360))
    old = bt.COST; bt.COST = 150
    show(f"   ≥{pct}% exit 3:15, costs ₹150", P.run(sig, 500, None, 360)); bt.COST = old
    base = P.IV_SAVE = None
# entry 2:55 / 3:05 sensitivity
for at, lab in ((340, "2:55"), (350, "3:05")):
    show(f"entry {lab} ≥0.8% SL500 no target exit 3:15", P.run(P.lasthalf(at, 0.8), 500, None, 360))
# combined with the 9:30 rule (both can happen on the same day; they never overlap in time)
m930 = P.run(P.BASE, 750, 750, 330)
l = P.run(P.lasthalf(345, 0.8), 500, None, 360)
show("COMBINED: 9:30 rule + 3:00 rule (≥0.8%, exit 3:15)", sorted(m930 + l))
l6 = P.run(P.lasthalf(345, 0.6), 500, None, 360)
show("COMBINED: 9:30 rule + 3:00 rule (≥0.6%, exit 3:15)", sorted(m930 + l6))
