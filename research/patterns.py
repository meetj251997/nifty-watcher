"""Ideas from the literature, tested on Nifty 1-min 2017-2026, 1 lot ITM weekly option, ₹90 costs.
Split: pick on 2017-22, check 2023-24, report untouched 2025-26."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, ".")
import bt, grid
O, H, L, C, N = bt.O, bt.H, bt.L, bt.C, bt.N
H5, L5, C5 = grid.H5, grid.L5, grid.C5
O5 = O.reshape(N, 75, 5)[:, :, 0]
H15 = H.reshape(N, 25, 15).max(2); L15 = L.reshape(N, 25, 15).min(2)
C15 = C.reshape(N, 25, 15)[:, :, -1]; O15 = O.reshape(N, 25, 15)[:, :, 0]

def run(trades, sl=750, tg=750, tm=330):
    res = []
    for i, m, call in trades:
        if m >= tm: continue
        p0, fav, adv, pc, ms = bt.path(i, m, call, end=370)
        pnl, xm, _ = bt.exits(p0, fav, adv, pc, ms, sl, tg, tm)
        res.append((i, pnl - bt.COST))
    return res

def stats(res):
    if not res: return None
    p = np.array([r[1] for r in res]); ix = np.array([r[0] for r in res])
    mon = pd.Series(0.0, index=sorted(set(bt.MONTH))); mon.update(pd.Series(p).groupby(bt.MONTH[ix]).sum())
    yr = bt.YEAR[ix]
    eq = np.cumsum(p); dd = (eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()
    per = lambda a, b: mon[[a <= k // 100 <= b for k in mon.index]].mean()
    return dict(n=len(p), tpm=len(p) / len(mon), win=(p > 0).mean(), avg=p.mean(), mon=mon.mean(),
                tr=per(2017, 2022), va=per(2023, 2024), ut=per(2025, 2026), pos=(mon > 0).mean(), dd=dd)

def show(label, res):
    s = stats(res)
    if not s: print(f"{label:52s} no trades"); return s
    print(f"{label:52s} n {s['n']:4d} ({s['tpm']:.1f}/mo) win {100*s['win']:3.0f}% avg ₹{s['avg']:5.0f} | ₹/mo {s['mon']:5.0f} "
          f"| 17-22 {s['tr']:5.0f} 23-24 {s['va']:5.0f} 25-26 {s['ut']:5.0f} | months>0 {100*s['pos']:.0f}% | drop ₹{s['dd']:,.0f}")
    return s

# ---------- base 9:30 rule (current bot)
def first15(pct=0.3, ref="open", ema=True):
    out = []
    for i in range(N):
        base = O[i, 0] if ref == "open" else bt.prev_close[i]
        if np.isnan(base): continue
        mv = C[i, 14] - base
        if abs(mv) < O[i, 0] * pct / 100: continue
        call = mv > 0
        if ema and not grid.filt_ok(i, 2, call, "ema"): continue
        out.append((i, 15, bool(call)))
    return out
BASE = first15()

print("=== A. Literature idea: measure the morning move from YESTERDAY'S CLOSE (Gao et al. 2018) ===")
show("9:30 rule, move from today's open (current)", run(BASE))
for pct in (0.3, 0.5, 0.7):
    show(f"9:30 rule, move from yesterday's close ≥{pct}%", run(first15(pct, "prev")))

print("\n=== B. Candle-shape filters on the 9:30 rule (first 15-min candle = 9:15-9:29) ===")
def filt(trades, fn):
    return [t for t in trades if fn(*t)]
def clv(i, call):       # where the 15-min candle closed inside its range: 1 = at the high
    rng = H15[i, 0] - L15[i, 0]
    c = (C15[i, 0] - L15[i, 0]) / rng if rng > 0 else 0.5
    return c if call else 1 - c
def body(i):
    rng = H15[i, 0] - L15[i, 0]
    return abs(C15[i, 0] - O15[i, 0]) / rng if rng > 0 else 0
for th in (0.6, 0.7, 0.8):
    show(f"+ closed in top {int((1-th)*100)}% of its range (strong close)", run(filt(BASE, lambda i, m, c: clv(i, c) >= th)))
show("+ weak close (bottom half of range), for comparison", run(filt(BASE, lambda i, m, c: clv(i, c) < 0.5)))
for th in (0.5, 0.6, 0.7):
    show(f"+ big body ≥{int(th*100)}% of range (marubozu-like)", run(filt(BASE, lambda i, m, c: body(i) >= th)))
show("+ first 5-min candle same direction", run(filt(BASE, lambda i, m, c: (C5[i, 0] > O5[i, 0]) == c)))
show("+ all three 5-min candles same direction", run(filt(BASE, lambda i, m, c: all((C5[i, k] > O5[i, k]) == c for k in range(3)))))
show("+ gap in the same direction", run(filt(BASE, lambda i, m, c: (bt.gap[i] > 0) == c)))
show("+ gap against (morning reversed the gap)", run(filt(BASE, lambda i, m, c: (bt.gap[i] > 0) != c)))
prev_up = lambda i: C[i - 1, -1] > O[i - 1, 0] if i > 0 else False
show("+ yesterday's candle same colour", run(filt(BASE, lambda i, m, c: i > 0 and prev_up(i) == c)))
show("+ yesterday's candle opposite colour", run(filt(BASE, lambda i, m, c: i > 0 and prev_up(i) != c)))
show("+ not on expiry day", run(filt(BASE, lambda i, m, c: not bt.IS_EXP[i])))
show("+ only on expiry day", run(filt(BASE, lambda i, m, c: bool(bt.IS_EXP[i]))))
for wd, name in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri"]):
    show(f"   only {name}", run(filt(BASE, lambda i, m, c, wd=wd: bt.WEEKDAY[i] == wd)))

print("\n=== C. Literature idea: last half-hour momentum (Gao 2018; Baltussen et al. 2021) ===")
def lasthalf(at=345, pct=0.3, ref="prev"):
    out = []
    for i in range(1, N):
        base = bt.prev_close[i] if ref == "prev" else O[i, 0]
        mv = C[i, at - 1] - base
        if abs(mv) >= O[i, 0] * pct / 100: out.append((i, at, bool(mv > 0)))
    return out
for at, label in ((345, "3:00"), (330, "2:45")):
    for pct in (0.3, 0.6, 1.0):
        show(f"buy at {label} in the day's direction (≥{pct}% since yday close), exit 3:25", run(lasthalf(at, pct), 750, 750, 370))
        show(f"   same, no target", run(lasthalf(at, pct), 750, None, 370))

print("\n=== D. Classic candlestick patterns as their own signals (5-min and 15-min bars, 9:45-1:45, first one of the day) ===")
def pattern_sig(kind, tf=5, start=30, end=270):
    out = []
    for i in range(N):
        if tf == 5: o, h, l, c, step = O5[i], H5[i], L5[i], C5[i], 5
        else: o, h, l, c, step = O15[i], H15[i], L15[i], C15[i], 15
        for b in range(max(2, start // step), end // step):
            rng = h[b] - l[b]
            if rng <= 0: continue
            bod = abs(c[b] - o[b]); up = c[b] > o[b]
            lower = min(o[b], c[b]) - l[b]; upper = h[b] - max(o[b], c[b])
            sig = None
            if kind == "engulfing":
                if up and c[b-1] < o[b-1] and c[b] > o[b-1] and o[b] < c[b-1]: sig = True
                if (not up) and c[b-1] > o[b-1] and c[b] < o[b-1] and o[b] > c[b-1]: sig = False
            elif kind == "hammer/shooting star":
                trend_dn = c[b-1] < c[b-2]; trend_up = c[b-1] > c[b-2]
                if lower >= 2 * bod and upper <= 0.3 * rng and trend_dn: sig = True
                if upper >= 2 * bod and lower <= 0.3 * rng and trend_up: sig = False
            elif kind == "three soldiers/crows":
                if all(c[k] > o[k] for k in (b-2, b-1, b)) and c[b] > c[b-1] > c[b-2]: sig = True
                if all(c[k] < o[k] for k in (b-2, b-1, b)) and c[b] < c[b-1] < c[b-2]: sig = False
            elif kind == "inside bar breakout":
                if h[b-1] <= h[b-2] and l[b-1] >= l[b-2]:
                    if c[b] > h[b-2]: sig = True
                    elif c[b] < l[b-2]: sig = False
            elif kind == "marubozu":
                if bod >= 0.9 * rng and rng >= np.median(h[:b] - l[:b]) * 1.5: sig = up
            if sig is not None:
                m = step * b + step
                if m < 320: out.append((i, m, bool(sig)))
                break
    return out
for kind in ("engulfing", "hammer/shooting star", "three soldiers/crows", "inside bar breakout", "marubozu"):
    for tf in (5, 15):
        show(f"{kind} ({tf}-min)", run(pattern_sig(kind, tf)))
