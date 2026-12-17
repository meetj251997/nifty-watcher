"""Runtime exit decisions for the FIRST15 trade: book ₹750, or let it run when the chart is strong."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, ".")
import bt, grid
LOT = bt.LOT
def signals(pct=0.3):
    out = []
    for i in range(bt.N):
        mv = bt.C[i, 14] - bt.O[i, 0]
        if abs(mv) < bt.O[i, 0] * pct / 100: continue
        call = mv > 0
        if grid.filt_ok(i, 2, call, "ema"): out.append((i, 15, bool(call), abs(mv) / bt.O[i, 0] * 100))
    return out
SIG = signals()

def sim(rule, sl=750, tmax=330):
    pn, idx = [], []
    for i, m, call, mvpct in SIG:
        p0, fav, adv, pc, ms = bt.path(i, m, call, end=370)
        n = int(np.searchsorted(ms, tmax, side="right"))
        stop = p0 - sl / LOT
        out, mode, best = None, "normal", p0
        for j in range(n):
            minute = ms[j]
            if adv[j] <= stop:
                out = (stop - p0) * LOT; break
            best = max(best, fav[j])
            gain = (fav[j] - p0) * LOT
            if mode == "normal" and gain >= 750:
                strong = rule(i, minute, call, mvpct)
                if not strong:
                    out = 750.0; break
                mode = "run"
                stop = max(stop, p0 + 500 / LOT)          # lock +₹500 the moment we decide to let it run
            if mode == "run":
                stop = max(stop, best - 750 / LOT, p0 + 500 / LOT)   # then trail ₹750 behind the best price
        if out is None:
            out = (pc[n - 1] - p0) * LOT
        pn.append(out - bt.COST); idx.append(i)
    return np.array(pn), np.array(idx)

def ema_strong(i, minute, call, mvpct):
    b = minute // 5 - 1
    if b < 0: return False
    c, e = grid.C5[i, b], grid.EMA5[i, b]
    return (c > e + 0.001 * c) if call else (c < e - 0.001 * c)
def early(i, minute, call, mvpct): return minute <= 75           # +₹750 reached by 10:30
def bigmove(i, minute, call, mvpct): return mvpct >= 0.5
def early_and_ema(i, minute, call, mvpct): return early(i, minute, call, mvpct) and ema_strong(i, minute, call, mvpct)
def always(i, minute, call, mvpct): return True
def never(i, minute, call, mvpct): return False

def line(label, pn, idx):
    y = pd.Series(pn).groupby(bt.YEAR[idx]).sum()
    mon = pd.Series(0.0, index=sorted(set(bt.MONTH))); mon.update(pd.Series(pn).groupby(bt.MONTH[idx]).sum())
    eq = np.cumsum(pn); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()
    print(f"{label:48s} wins {100*(pn>0).mean():3.0f}% | ₹/month {mon.mean():6,.0f} (2023+ {mon[mon.index>=202301].mean():6,.0f}) | "
          f"months>0 {100*(mon>0).mean():3.0f}% | years>0 {(y>0).sum()}/10 | worst drop ₹{dd:,.0f}")

line("Always book ₹750", *sim(never))
line("At +₹750 always lock ₹500 and trail ₹750", *sim(always))
line("At +₹750: run only if chart strong (EMA gap)", *sim(ema_strong))
line("At +₹750: run only if reached by 10:30", *sim(early))
line("At +₹750: run only if by 10:30 AND chart strong", *sim(early_and_ema))
line("At +₹750: run only if first 15 min moved ≥0.5%", *sim(bigmove))
