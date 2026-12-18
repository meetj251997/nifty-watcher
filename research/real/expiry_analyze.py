"""Expiry-day afternoon momentum: robustness on both real-price sources."""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/home/claude/research/work")
import bt

OUTD = "/home/claude/nifty-watcher/research/real/out"
COST = 90.0


def load(tag):
    z = np.load(f"{OUTD}/expiry_{tag}.npz")
    days = [str(d) for d in z["days"]]
    rows = [bt.DI.get(pd.Timestamp(d).date()) for d in days]
    ok = [k for k, r in enumerate(rows) if r is not None]
    return dict(days=np.array(days)[ok], si=np.array([rows[k] for k in ok]), P=z["P"][ok], P0=z["P0"][ok],
                E=list(z["E"]), X=list(z["X"]), SL=list(z["SL"]), TG=list(z["TG"]), DELAY=list(z["DELAY"]))


def trades(Z, e, th, x, sl, tg, kind=0, delay=1, mode="mom"):
    si = Z["si"]
    ei = Z["E"].index(e)
    mv = (bt.C[si, e - 1] - bt.O[si, 0]) / bt.O[si, 0] * 100
    up = (mv > 0) if mode == "mom" else (mv < 0)
    m = np.abs(mv) >= th
    P = Z["P"][:, ei, :, kind, Z["DELAY"].index(delay), Z["X"].index(str(x)), Z["SL"].index(sl), Z["TG"].index(tg)]
    v = np.where(up, P[:, 0], P[:, 1]) - COST
    p0 = np.where(up, Z["P0"][:, ei, 0, kind], Z["P0"][:, ei, 1, kind])
    df = pd.DataFrame({"d": Z["days"], "pnl": v, "p0": p0})[m]
    return df.dropna(subset=["pnl"])


def line(df, label):
    if df.empty:
        return f"{label:40s} no trades"
    per = np.where(df.d < "2023", "21-22", np.where(df.d < "2025", "23-24", "25-26"))
    g = df.groupby(per).pnl.mean().round(0).astype(int).to_dict()
    eq = df.pnl.cumsum()
    dd = (eq - np.maximum.accumulate(np.r_[0, eq.values])[1:]).min()
    return (f"{label:40s} n {len(df):3d} win {100 * (df.pnl > 0).mean():3.0f}% avg ₹{df.pnl.mean():5.0f} "
            f"worst ₹{df.pnl.min():6.0f} drop ₹{dd:7,.0f} | {g}")


if __name__ == "__main__":
    A = load("A")
    print("A expiry days", len(A["days"]), A["days"][0], A["days"][-1])
    base = dict(e=285, th=0.5, x="+60", sl=0, tg=1500)
    print(line(trades(A, **base), "CANDIDATE (14:00, ≥0.5%, +60, no SL, T1500)"))
    print("\n-- entry time (same everything else)")
    for e in A["E"]:
        print(line(trades(A, **{**base, "e": e}), f"entry {9 + (15 + e) // 60}:{(15 + e) % 60:02d}"))
    print("\n-- threshold")
    for th in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8):
        print(line(trades(A, **{**base, "th": th}), f"threshold {th}%"))
    print("\n-- exit")
    for x in A["X"]:
        print(line(trades(A, **{**base, "x": x}), f"exit {x}"))
    print("\n-- stop / target")
    for sl in A["SL"]:
        for tg in A["TG"]:
            print(line(trades(A, **{**base, "sl": sl, "tg": tg}), f"SL {sl} TG {tg}"))
    print("\n-- execution")
    print(line(trades(A, **base, delay=2), "bought 2 minutes late"))
    print(line(trades(A, **base, kind=1), "ATM instead of 1-ITM"))
    print(line(trades(A, **base, mode="rev"), "OPPOSITE direction (should lose)"))
    print("\n-- by weekday era")
    t = trades(A, **base)
    print(line(t[t.d < "2025-09-01"], "Thursday-expiry era (to Aug 2025)"))
    print(line(t[t.d >= "2025-09-01"], "Tuesday-expiry era (Sep 2025 on)"))
    try:
        B = load("B")
        print("\n== Source B (independent prices) expiry days", len(B["days"]), B["days"][0], B["days"][-1])
        tb = trades(B, **base)
        ta = trades(A, **base)
        j = ta.merge(tb, on="d", suffixes=("_a", "_b"))
        print(line(tb, "CANDIDATE on source B"))
        print(line(ta[ta.d >= tb.d.min()], "CANDIDATE on source A, same period"))
        print(f"same days {len(j)}: per-trade corr {j.pnl_a.corr(j.pnl_b):.2f}, avg A ₹{j.pnl_a.mean():.0f} B ₹{j.pnl_b.mean():.0f}")
        for th in (0.3, 0.5):
            for e in (270, 285, 300):
                print(line(trades(B, **{**base, "th": th, "e": e}), f"B: entry {e} th {th}"))
    except FileNotFoundError:
        print("no source B file")
