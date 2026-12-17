import glob, numpy as np, pandas as pd
files = sorted(glob.glob("/home/claude/research/nd/1min/*/*.csv"))
df = pd.concat([pd.read_csv(f, usecols=["Timestamp", "Open", "High", "Low", "Close"]) for f in files])
df["ts"] = pd.to_datetime(df["Timestamp"])
df = df.drop_duplicates("ts").sort_values("ts")
df["d"] = df["ts"].dt.date
df["m"] = (df["ts"].dt.hour * 60 + df["ts"].dt.minute) - (9 * 60 + 15)   # minute of session, 0 = 9:15
df = df[(df["m"] >= 0) & (df["m"] < 375)]
days = sorted(df["d"].unique())
O = np.full((len(days), 375), np.nan); H = O.copy(); L = O.copy(); C = O.copy()
idx = {d: i for i, d in enumerate(days)}
di = df["d"].map(idx).values; mi = df["m"].values
O[di, mi] = df["Open"].values; H[di, mi] = df["High"].values; L[di, mi] = df["Low"].values; C[di, mi] = df["Close"].values
cnt = (~np.isnan(C)).sum(1)
print("days", len(days), "first", days[0], "last", days[-1])
print("minutes per day: min", cnt.min(), "pct<370", (cnt < 370).mean().round(3))
short = [(str(days[i]), int(cnt[i])) for i in np.where(cnt < 370)[0]]
print("short days sample", short[:15], len(short))
# forward-fill small gaps inside a day
for A in (O, H, L, C):
    pass
C = pd.DataFrame(C).ffill(axis=1).values
O = np.where(np.isnan(O), C, O); H = np.where(np.isnan(H), C, H); L = np.where(np.isnan(L), C, L)
keep = cnt >= 360
np.savez_compressed("/home/claude/research/work/nifty1m.npz", days=np.array([str(d) for d in days])[keep],
                    O=O[keep], H=H[keep], L=L[keep], C=C[keep])
print("kept", keep.sum())
# sanity: some closes
for d in ("2026-11-27", "2026-11-30", "2026-12-16", "2026-12-17"):
    i = idx.get(pd.Timestamp(d).date())
    print(d, "open", O[i, 0], "close 15:29", C[i, 374], "high", np.nanmax(H[i]), "low", np.nanmin(L[i]))
