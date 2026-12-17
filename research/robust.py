import sys, json, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/research/work")
import bt, deep
C = [("PDHL buf10 from30 until315 twap", 1000, None, 330), ("FIRST15 40pts ema", 750, None, 330),
     ("FIRST60 40pts gap", 500, None, 360), ("TREND@285 80pts none", 750, None, 360), ("MID until315 ema", 1000, None, 360)]
base_iv, base_ivx, base_cost = bt.IV.copy(), bt.IV_EXPDAY.copy(), bt.COST
for name, sl, tg, tmax in C:
    out = {}
    for label, ivk, cost, trail in [("base", 1.0, 90, None), ("cost150", 1.0, 150, None), ("IV-20%", 0.8, 90, None),
                                    ("IV+20%", 1.2, 90, None), ("trail1000/500", 1.0, 90, (1000, 500)),
                                    ("trail1500/750", 1.0, 90, (1500, 750))]:
        bt.IV[:] = base_iv * ivk; bt.IV_EXPDAY[:] = base_ivx * ivk; bt.COST = cost
        pn, idx = deep.run(name, sl, tg, tmax, trail)
        srt = np.sort(pn)[::-1]
        top = max(1, int(len(pn) * 0.02))
        out[label] = {"avg": round(pn.mean()), "net": round(pn.sum()), "without_best_2%": round(srt[top:].sum()),
                      "2023+": round(pn[bt.YEAR[idx] >= 2023].sum())}
    bt.IV[:] = base_iv; bt.IV_EXPDAY[:] = base_ivx; bt.COST = base_cost
    print(name, sl, tmax, json.dumps(out))
