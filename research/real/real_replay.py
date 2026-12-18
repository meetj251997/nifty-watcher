"""Replay candidate trades on REAL 1-minute Nifty option prices (runs on GitHub Actions; needs internet).

Sources (Hugging Face, public):
  A = thetrademarkk/india-index-options-1m   options/NIFTY/{EXPIRY}.parquet   (~2021-2026)
  B = rissin/nse-options-intraday            upstox_intraday/NIFTY/NIFTY_{YEAR}.parquet (Oct 2024-2026)

Input : research/real/candidates.csv (from the research engine)
Output: research/real/out/trades_{A,B}.csv (one row per candidate x strike x fill x exit plan, P&L only)
        research/real/out/coverage_{A,B}.csv, research/real/out/log.txt
Raw option prices are NOT saved or committed; only per-trade results.
"""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

LOT = 65
HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
LOG = open(OUT / "log.txt", "a")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n")
    LOG.flush()


# ------------------------------------------------------------------ exit plans
AM_PLANS = [(sl, tg, 330) for sl in (500, 750, 1000) for tg in (500, 750, 1000, 0)]
PM_PLANS = [(sl, tg, tm) for sl in (500, 750, 0) for tg in (0, 750) for tm in (355, 360, 365)]
PM10_PLANS = [(sl, tg, tm) for sl in (500, 0) for tg in (0,) for tm in (360, 365)]
PLANS = {"AM": AM_PLANS, "PM": PM_PLANS, "PM10": PM10_PLANS}


def simulate(bars: pd.DataFrame, entry_min: int, fill: str, sl_rs: float, tg_rs: float, tmax: int):
    """bars: index = minute of session (0 = 9:15), columns open/high/low/close (missing minutes absent).
    Returns (p0, gross ₹, exit minute, reason) or None if no price near entry."""
    e = bars.loc[entry_min:entry_min + 2]
    if e.empty:
        return None
    first = int(e.index[0])
    if fill == "o":
        p0 = float(e["open"].iloc[0])
        scan = bars.loc[first:tmax]
    else:                                   # one minute late: buy at the entry bar's close
        p0 = float(e["close"].iloc[0])
        scan = bars.loc[first + 1:tmax]
    if not np.isfinite(p0) or p0 <= 0:
        return None
    sl = p0 - sl_rs / LOT if sl_rs else -np.inf
    tg = p0 + tg_rs / LOT if tg_rs else np.inf
    for j, (m, r) in enumerate(scan.iterrows()):
        hit_sl = r["low"] <= sl
        hit_tg = r["high"] >= tg
        if hit_sl:                           # same bar -> stop first (conservative)
            px = min(sl, r["open"]) if (j > 0 or fill == "c") else sl
            return p0, (px - p0) * LOT, int(m), "S"
        if hit_tg:
            return p0, (tg - p0) * LOT, int(m), "G"
    if scan.empty:
        return p0, 0.0, first, "T"
    last = scan.iloc[-1]
    return p0, (float(last["close"]) - p0) * LOT, int(scan.index[-1]), "T"


def norm(df: pd.DataFrame) -> pd.DataFrame:
    """Common columns: day (YYYY-MM-DD), m (minute of session), strike (int), typ (CE/PE), expiry (YYYY-MM-DD), OHLC."""
    cols = {c.lower(): c for c in df.columns}
    df = df.rename(columns={v: k for k, v in cols.items()})
    ts = pd.to_datetime(df["timestamp"], errors="coerce")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    df["day"] = ts.dt.strftime("%Y-%m-%d")
    df["m"] = (ts.dt.hour * 60 + ts.dt.minute) - (9 * 60 + 15)
    df["strike"] = pd.to_numeric(df["strike"].astype(str).str.replace(",", ""), errors="coerce").round().astype("Int64")
    t = df["option_type"].astype(str).str.upper().str.strip()
    df["typ"] = np.where(t.str.startswith("C"), "CE", np.where(t.str.startswith("P"), "PE", t))
    df["expiry"] = pd.to_datetime(df["expiry"].astype(str), errors="coerce").dt.strftime("%Y-%m-%d")
    for c in ("open", "high", "low", "close"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    if "volume" not in df:
        df["volume"] = np.nan
    return df[["day", "m", "strike", "typ", "expiry", "open", "high", "low", "close", "volume"]]


def replay(cands: pd.DataFrame, data_for, tag: str):
    """data_for(day, expiry_guess) -> (DataFrame normalised for that day at the nearest expiry, expiry used) or (None, why)."""
    rows, cov = [], []
    for day, grp in cands.groupby("date"):
        try:
            dfd, used = data_for(day, grp["expiry"].iloc[0])
        except Exception as ex:                       # noqa: BLE001
            dfd, used = None, f"error {ex!r}"[:120]
        if dfd is None:
            for _, c in grp.iterrows():
                cov.append(dict(id=c["id"], ok=0, why=used))
            continue
        for _, c in grp.iterrows():
            typ = "CE" if c["call"] == 1 else "PE"
            for kind in ("itm", "atm"):
                k = int(c[f"k_{kind}"])
                b = dfd[(dfd["strike"] == k) & (dfd["typ"] == typ)].sort_values("m").drop_duplicates("m")
                b = b.set_index("m")[["open", "high", "low", "close", "volume"]]
                b = b[(b.index >= 0) & (b.index < 375)]
                ok = int(c["entry_min"]) in b.index or not b.loc[int(c["entry_min"]):int(c["entry_min"]) + 2].empty
                cov.append(dict(id=c["id"], kind=kind, ok=int(ok), why="" if ok else "no bar near entry",
                                expiry_used=used, expiry_mine=c["expiry"], bars=len(b),
                                vol_entry=float(b["volume"].loc[int(c["entry_min"]):int(c["entry_min"]) + 2].sum()) if ok else np.nan))
                if not ok:
                    continue
                for fill in ("o", "c"):
                    for sl, tg, tm in PLANS[c["rule"]]:
                        r = simulate(b, int(c["entry_min"]), fill, sl, tg, tm)
                        if r is None:
                            continue
                        p0, g, xm, why = r
                        rows.append(dict(id=c["id"], kind=kind, fill=fill, sl=sl, tg=tg, tmax=tm,
                                         p0=round(p0, 2), gross=round(g, 1), exit_m=xm, reason=why, src=tag))
        log(tag, day, "ok" if dfd is not None else used)
    pd.DataFrame(rows).to_csv(OUT / f"trades_{tag}.csv", index=False)
    pd.DataFrame(cov).to_csv(OUT / f"coverage_{tag}.csv", index=False)
    log(tag, "done: trade rows", len(rows))


# ------------------------------------------------------------------ source A
def source_a(cands):
    from huggingface_hub import HfApi, hf_hub_download
    repo = "thetrademarkk/india-index-options-1m"
    files = [f for f in HfApi().list_repo_files(repo, repo_type="dataset") if f.startswith("options/NIFTY/")]
    exps = {}
    for f in files:
        stem = Path(f).stem
        e = pd.to_datetime(stem, errors="coerce")
        if pd.notna(e):
            exps[e.strftime("%Y-%m-%d")] = f
    log("A: NIFTY option files", len(files), "parsed expiries", len(exps),
        "range", min(exps) if exps else None, max(exps) if exps else None, "sample", files[:3])
    elist = sorted(exps)
    cache = {}

    def load(e):
        if e not in cache:
            while len(cache) >= 2:                     # keep memory small: two expiries at a time
                cache.pop(next(iter(cache)))
            p = hf_hub_download(repo, exps[e], repo_type="dataset", local_dir="/tmp/hfA")
            raw = pd.read_parquet(p)
            if not getattr(load, "shown", False):
                log("A schema:", dict(raw.dtypes.astype(str)))
                log("A head:\n" + raw.head(3).to_string())
                load.shown = True
            cache[e] = norm(raw)
            os.remove(p) if os.path.exists(p) else None
        return cache[e]

    def data_for(day, _guess):
        nxt = [e for e in elist if e >= day]
        for e in nxt[:2]:                              # nearest expiry that actually has this day
            df = load(e)
            dfd = df[df["day"] == day]
            if not dfd.empty:
                return dfd, e
        return None, "no expiry file with this day"

    replay(cands, data_for, "A")


# ------------------------------------------------------------------ source B
def source_b(cands):
    import pyarrow.dataset as ds
    import pyarrow.compute as pc
    from huggingface_hub import hf_hub_download
    repo = "rissin/nse-options-intraday"
    c = cands[cands["date"] >= "2024-10-01"]
    for year, cy in c.groupby(c["date"].str[:4]):
        try:
            p = hf_hub_download(repo, f"upstox_intraday/NIFTY/NIFTY_{year}.parquet", repo_type="dataset", local_dir="/tmp/hfB")
        except Exception as ex:                        # noqa: BLE001
            log("B: no file for", year, repr(ex)[:150])
            continue
        d = ds.dataset(p)
        log("B schema", year, d.schema)
        days = sorted(cy["date"].unique())
        flt = pc.field("date").isin(days) if "date" in d.schema.names else None
        raw = d.to_table(filter=flt).to_pandas()
        if year == min(c["date"].str[:4]):
            log("B head:\n" + raw.head(3).to_string())
        df = norm(raw)
        df = df[df["day"].isin(days)]

        def data_for(day, _guess, df=df):
            dd = df[df["day"] == day]
            if dd.empty:
                return None, "day missing"
            e = sorted(x for x in dd["expiry"].dropna().unique() if x >= day)
            if not e:
                return None, "no expiry >= day"
            return dd[dd["expiry"] == e[0]], e[0]

        replay(cy, data_for, f"B{year}")
        del raw, df
        os.remove(p) if os.path.exists(p) else None


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "AB"
    cands = pd.read_csv(HERE / "candidates.csv", dtype={"date": str, "expiry": str})
    log("candidates", len(cands), cands["rule"].value_counts().to_dict())
    for name, fn in (("A", source_a), ("B", source_b)):
        if name in which:
            try:
                fn(cands)
            except Exception:                          # noqa: BLE001
                log(f"source {name} FAILED:\n" + traceback.format_exc())
