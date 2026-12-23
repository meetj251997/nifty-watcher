"""Swing-trading test, Rs 15,000 cash, no margin. Daily Yahoo prices (split/dividend adjusted).
Signal at close t -> trade at open t+1. Fixed slots (15000/K), compounding. Groww-style delivery costs.
Choose on 2010-18 AND 2019-22; 2023-26 is reported only after selection.
Caveat: stock list is today's large caps (survivorship bias), so stock rules are compared with holding the SAME
stocks equally weighted, not only with the Nifty ETF. ETFs do not have that bias."""
import sys, itertools
from pathlib import Path
import numpy as np, pandas as pd
CAP = 15000.0
OUT = Path(__file__).parent / "out"
ETF = ["NIFTYBEES", "BANKBEES", "JUNIORBEES", "GOLDBEES", "ITBEES"]
STK = """RELIANCE HDFCBANK ICICIBANK INFY TCS ITC LT AXISBANK SBIN BHARTIARTL KOTAKBANK HINDUNILVR BAJFINANCE MARUTI
ASIANPAINT SUNPHARMA TITAN ULTRACEMCO NTPC ONGC POWERGRID TATASTEEL JSWSTEEL HINDALCO WIPRO HCLTECH TECHM CIPLA
DRREDDY GRASIM ADANIPORTS ADANIENT COALINDIA BPCL IOC HEROMOTOCO EICHERMOT BAJAJ-AUTO NESTLEIND BRITANNIA INDUSINDBK
TATACONSUM APOLLOHOSP BEL M&M VEDL GAIL DABUR PIDILITIND SHRIRAMFIN YESBANK ZEEL IDEA PNB SAIL""".split()

def side_cost(v, sell):
    brk = min(20.0, max(5.0, 0.001 * v))
    exch = 0.000035 * v
    c = brk + exch + 0.18 * (brk + exch) + 0.001 * v          # STT 0.1% each side
    return c + (23.6 if sell else 0.00015 * v)                  # DP charge on sell / stamp duty on buy

def load():
    import yfinance as yf
    d = yf.download([x + ".NS" for x in ETF + STK], start="2008-06-01", auto_adjust=True, progress=False, group_by="column", threads=False)
    f = lambda k: d[k].rename(columns=lambda c: c[:-3])
    O, H, L, C = (f(k) for k in ("Open", "High", "Low", "Close"))
    good = C[["RELIANCE", "INFY", "ITC", "SBIN"]].notna().sum(axis=1) >= 3
    O, H, L, C = (x[good] for x in (O, H, L, C))
    O, H, L, C = (x.where(x > 0) for x in (O, H, L, C))
    # blank out obvious bad ticks: >45% one-day moves
    bad = C.pct_change(fill_method=None).abs() > 0.45
    print("rows", len(C), C.index[0].date(), C.index[-1].date(), "suspicious jumps", {k: int(v) for k, v in bad.sum().items() if v})
    print("missing entirely", [c for c in ETF + STK if c not in C or C[c].notna().sum() < 500])
    return O, H, L, C, bad

def sim(O, H, L, C, bad, entry, exit_, rank, K, stop, maxhold, t_from, t_to):
    """Fresh start in each period. Compounding: slot = equity/K. Cost % is that of a Rs 15,000 account.
    Returns daily returns and trades as Rs on a 15000/K slot."""
    slot0 = CAP / K; cb = side_cost(slot0, False) / slot0; cs = side_cost(slot0, True) / slot0
    cash, pos, prev, daily, tr = 1.0, {}, 1.0, [], []       # pos[j] = [units, entry price, day, last price]
    def close(j, px, t):
        nonlocal cash
        u, p0, t0, _ = pos.pop(j); cash += u * px * (1 - cs); tr.append((px * (1 - cs) / (p0 * (1 + cb)) - 1) * slot0)
    for t in range(max(t_from, 1), t_to):
        for j in list(pos):
            if bad[t, j]:                                     # bad tick/demerger: rescale so it has no P&L
                if np.isfinite(C[t, j]):
                    f = pos[j][3] / C[t, j]; pos[j][0] *= f; pos[j][1] /= f; pos[j][3] = C[t, j]
                continue
            if np.isfinite(O[t, j]) and (exit_[t - 1, j] or t - pos[j][2] >= maxhold): close(j, O[t, j], t)
        free = K - len(pos)
        if free > 0:
            eq = cash + sum(p[0] * p[3] for p in pos.values())
            c = [j for j in np.flatnonzero(entry[t - 1]) if j not in pos and np.isfinite(O[t, j]) and np.isfinite(C[t, j]) and not bad[t, j]]
            c.sort(key=lambda j: -rank[t - 1, j])
            for j in c[:free]:
                a = min(eq / K, cash)
                if a <= 0: break
                cash -= a; pos[j] = [a / (1 + cb) / O[t, j], O[t, j], t, O[t, j]]
        for j in list(pos):
            if bad[t, j] or not np.isfinite(C[t, j]): continue
            sl = pos[j][1] * (1 - stop)
            if stop and np.isfinite(L[t, j]) and L[t, j] <= sl:
                close(j, min(sl, O[t, j]) if np.isfinite(O[t, j]) else sl, t); continue
            pos[j][3] = C[t, j]
        eq = cash + sum(p[0] * p[3] for p in pos.values())
        daily.append(eq / prev - 1); prev = eq
    return np.array(daily), tr


def main():
    OUT.mkdir(exist_ok=True)
    Od, Hd, Ld, Cd, badd = load(); idx = Cd.index
    per = {"A": (idx >= "2010-01-01") & (idx < "2019-01-01"), "B": (idx >= "2019-01-01") & (idx < "2023-01-01"), "C": idx >= "2023-01-01"}
    ret = Cd.pct_change(fill_method=None).where(~badd)
    print("\nBENCHMARKS, Rs/month on 15,000 (no costs)")
    benches = {"Nifty ETF hold": ret["NIFTYBEES"].fillna(0), "ETF list equal": ret[ETF].mean(axis=1).fillna(0), "Stock list equal": ret[[s for s in STK if s in ret]].mean(axis=1).fillna(0)}
    bm = {}
    for n, r in benches.items():
        bm[n] = {k: r[m].mean() * 21 * CAP for k, m in per.items()}; print(n, {k: round(v) for k, v in bm[n].items()})
    res = []
    for uni, cols in (("ETF", ETF), ("STOCK", [s for s in STK if s in Cd])):
        Cx, Ox, Hx, Lx, bx = Cd[cols], Od[cols], Hd[cols], Ld[cols], badd[cols]
        ma = {n: Cx.rolling(n).mean() for n in (5, 10, 20, 50, 100, 200)}
        dl = Cx.diff(); up = dl.clip(lower=0); dn = -dl.clip(upper=0)
        rsi = lambda n: 100 - 100 / (1 + up.ewm(alpha=1/n, adjust=False).mean() / dn.ewm(alpha=1/n, adjust=False).mean().replace(0, 1e-9))
        r2, r14 = rsi(2), rsi(14)
        trend = Cx > ma[200]; mom = {n: Cx / Cx.shift(n) - 1 for n in (63, 126, 252)}
        nif = Cd["NIFTYBEES"].ffill(); mkt = np.tile((nif > nif.rolling(200).mean()).values[:, None], (1, len(cols)))
        month_end = np.r_[idx.month[1:] != idx.month[:-1], False]
        me = np.tile(month_end[:, None], (1, len(cols)))
        S = []
        for th in (5, 10, 20):
            S.append((f"dip RSI2<{th}, sell >MA5", (r2 < th) & trend, Cx > ma[5], -r2, 15))
            S.append((f"dip RSI2<{th}, sell >MA10", (r2 < th) & trend, Cx > ma[10], -r2, 20))
        for th in (30, 35, 40): S.append((f"dip RSI14<{th}, sell >MA20", (r14 < th) & trend, Cx > ma[20], -r14, 40))
        for n, x in ((20, 10), (55, 20), (100, 50), (252, 50)):
            S.append((f"breakout {n}d, sell {x}d low", (Cx >= Cx.rolling(n).max()) & trend, Cx <= Cx.rolling(x).min(), mom[126], 10**6))
        for a, b in ((20, 50), (20, 100), (50, 200)): S.append((f"trend MA{a}>MA{b}", ma[a] > ma[b], ma[a] < ma[b], mom[126], 10**6))
        for K in ((1, 2) if uni == "ETF" else (1, 3, 5)):
            tests = [(n, e.values, x.values, r.fillna(-9e9).values, h) for n, e, x, r, h in S]
            for n in (63, 126, 252):
                top = mom[n].rank(axis=1, ascending=False) <= K
                keep = top & (mom[n] > 0)
                tests.append((f"monthly top momentum {n}d", keep.values & me, ~keep.values & me, mom[n].fillna(-9e9).values, 10**6))
            for name, e, x, rk, hold in tests:
                for filt in (0, 1):
                    for stop in (0, 0.05, 0.10):
                        row = dict(uni=uni, K=K, rule=name, mkt=filt, stop=stop)
                        for k, m in per.items():
                            ii = np.flatnonzero(m)
                            d, tt = sim(Ox.values, Hx.values, Lx.values, Cx.values, bx.values, e & mkt if filt else e, x, rk, K, stop, hold, ii[0], ii[-1] + 1)
                            assert np.isfinite(d).all(), (uni, name)
                            eq = np.r_[1, (1 + d).cumprod()]; mon = pd.Series(d * CAP, index=idx[m]).groupby(idx[m].strftime("%Y-%m")).sum()
                            row.update({f"rs{k}": mon.mean(), f"pos{k}": 100*(mon > 0).mean(), f"dd{k}": 100*(eq/np.maximum.accumulate(eq) - 1).min(),
                                        f"n{k}": len(tt)/len(mon), f"win{k}": 100*np.mean([p > 0 for p in tt]) if tt else np.nan, f"t{k}": mon.mean()/(mon.std()/np.sqrt(len(mon))+1e-9)})
                        res.append(row)
    R = pd.DataFrame(res); R.to_csv(OUT / "swing.csv", index=False)
    for n, r in benches.items():
        print(n, "worst drop %", {k: round(100*((1+r[m]).cumprod()/(1+r[m]).cumprod().cummax()-1).min()) for k, m in per.items()})
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 40)
    print("\nrules", len(R), "| positive share A/B/C:", [round((R[f"rs{k}"] > 0).mean(), 2) for k in "ABC"])
    for uni, b in (("ETF", "ETF list equal"), ("STOCK", "Stock list equal")):
        r = R[R.uni == uni]; ok = r[(r.rsA > bm[b]["A"]) & (r.rsB > bm[b]["B"]) & (r.tA > 1.5) & (r.tB > 1.5)]
        print(f"\n{uni}: {len(ok)} of {len(r)} beat '{b}' in BOTH A and B (after costs); in untouched C: positive {100*(ok.rsC>0).mean():.0f}%, beat list {100*(ok.rsC>bm[b]['C']).mean():.0f}%, beat Nifty ETF {100*(ok.rsC>bm['Nifty ETF hold']['C']).mean():.0f}%, median Rs/mo {ok.rsC.median():.0f}")
        z = r[(r.rsA > 0) & (r.rsB > 0)]
        print(f"{uni}: simply positive in A and B: {len(z)}; of those positive in C {100*(z.rsC>0).mean():.0f}%, beat Nifty ETF in C {100*(z.rsC>bm['Nifty ETF hold']['C']).mean():.0f}%, median C Rs/mo {z.rsC.median():.0f}")
        print(z.assign(s=z[["tA","tB"]].min(axis=1)).sort_values("s", ascending=False)[["K","rule","mkt","stop","rsA","rsB","rsC","nC","winC","posC","ddC"]].head(8).round(1).to_string(index=False))
        cols = ["K","rule","mkt","stop","rsA","rsB","rsC","tA","tB","tC","nC","winC","posC","ddA","ddB","ddC"]
        print(ok.assign(s=ok[["tA","tB"]].min(axis=1)).sort_values("s", ascending=False)[cols].head(15).round(2).to_string(index=False))
main()