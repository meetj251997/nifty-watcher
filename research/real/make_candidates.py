"""Candidate trades (2021 onward) for the real-premium replay.

Wider than the live rules so refinements can be tested by filtering later:
  AM   : 9:30 entry when |9:29 close - open| >= 0.2% of open (live rule: >= 0.3% and EMA agrees)
  PM   : 3:00 entry when |2:59 close - yesterday close| >= 0.4% of open (live rule: >= 0.8%)
  PM10 : 3:10 entry, same test at 3:09 (for the persistence idea)
Strike: 1-ITM (live) and ATM, from the spot at the entry bar open. Expiry: nearest weekly (my calendar; the
runner uses the dataset's own nearest expiry and reports any mismatch).
"""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/home/claude/research/work")
import bt, grid

O, H, L, C, N = bt.O, bt.H, bt.L, bt.C, bt.N
dret = np.r_[np.nan, np.diff(np.log(bt.close))] * 100              # daily % returns
sig60 = pd.Series(dret).rolling(60, min_periods=40).std().shift(0).values   # known after today's close...
sig60 = np.r_[np.nan, sig60[:-1]]                                   # ...so use yesterday's value
mrng = (H[:, :60].max(1) - L[:, :60].min(1)) / O[:, 0] * 100        # first-hour range %
mrng_avg = np.r_[np.nan, pd.Series(mrng).rolling(20, min_periods=10).mean().values[:-1]]
f15rng = (H[:, :15].max(1) - L[:, :15].min(1)) / O[:, 0] * 100      # first-15-min range %
f15_avg = np.r_[np.nan, pd.Series(f15rng).rolling(20, min_periods=10).mean().values[:-1]]
dayrng_at = lambda i, m: (H[i, :m].max() - L[i, :m].min()) / O[i, 0] * 100

rows = []
start = bt.DI.get(pd.Timestamp("2021-01-01").date()) or next(i for i, d in enumerate(bt.DAYS) if d.year >= 2021)
for i in range(start, N):
    d = bt.DAYS[i]
    base = dict(date=str(d), expiry=str(bt.EXP[i]), dte=int(bt.DTE[i]), is_exp=int(bt.IS_EXP[i]),
                weekday=int(bt.WEEKDAY[i]), rv20=round(float(bt.rv20[i]), 4) if not np.isnan(bt.rv20[i]) else np.nan,
                sig60=round(float(sig60[i]), 4) if not np.isnan(sig60[i]) else np.nan,
                gap=round(float(bt.gap[i]), 3) if not np.isnan(bt.gap[i]) else np.nan)
    # AM
    mv = C[i, 14] - O[i, 0]
    pct = mv / O[i, 0] * 100
    if abs(pct) >= 0.2:
        call = mv > 0
        spot = O[i, 15]
        atm = round(spot / 50) * 50
        rows.append({**base, "rule": "AM", "entry_min": 15, "call": int(call), "move_pct": round(pct, 4),
                     "ema_ok": int(grid.filt_ok(i, 2, call, "ema")), "spot": round(float(spot), 2),
                     "k_itm": bt.strike_for(spot, call), "k_atm": atm,
                     "f15rng": round(float(f15rng[i]), 4), "f15_avg": round(float(f15_avg[i]), 4)})
    # PM / PM10
    pc = bt.prev_close[i]
    if np.isnan(pc):
        continue
    for rule, m in (("PM", 345), ("PM10", 355)):
        mv = C[i, m - 1] - pc
        pct = mv / O[i, 0] * 100
        if abs(pct) < 0.4:
            continue
        call = mv > 0
        spot = O[i, m]
        atm = round(spot / 50) * 50
        rows.append({**base, "rule": rule, "entry_min": m, "call": int(call), "move_pct": round(pct, 4),
                     "ema_ok": -1, "spot": round(float(spot), 2), "k_itm": bt.strike_for(spot, call), "k_atm": atm,
                     "mrng": round(float(mrng[i]), 4), "mrng_avg": round(float(mrng_avg[i]), 4),
                     "dayrng": round(float(dayrng_at(i, m)), 4),
                     "move_open_pct": round(float((C[i, m - 1] - O[i, 0]) / O[i, 0] * 100), 4)})

df = pd.DataFrame(rows)
df.insert(0, "id", range(len(df)))
out = "/home/claude/nifty-watcher/research/real/candidates.csv"
import os
os.makedirs(os.path.dirname(out), exist_ok=True)
df.to_csv(out, index=False)
print(len(df), df["rule"].value_counts().to_dict(), df["date"].min(), df["date"].max())
live_am = df[(df.rule == "AM") & (df.move_pct.abs() >= 0.3) & (df.ema_ok == 1)]
live_pm = df[(df.rule == "PM") & (df.move_pct.abs() >= 0.8)]
print("live-rule trades in candidates: AM", len(live_am), "PM", len(live_pm))
