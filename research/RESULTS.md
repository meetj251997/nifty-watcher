# Strategy research, 17 Dec 2026

Data: NIFTY 50 1-minute candles, 3 Apr 2017 – 17 Dec 2026 (2,395 sessions), from
github.com/technovusin/nifty50-historical-data. 1 lot (65), 1-strike ITM weekly option, premium modelled with
Black-Scholes (volatility = 0.82 × 20-day realised, calibrated on the bot's real December premiums; checked within
~15%). Weekly expiry Thursday until Aug 2025, Tuesday after; monthly before Feb 2019. Costs ₹90 per trade
(charges + bid/ask). Stop-loss checked on 1-minute highs/lows (if stop and target are touched in the same minute,
the stop counts first).

## Main findings

| Rule | Trades | Wins | Avg per trade | Years positive | Notes |
|---|---|---|---|---|---|
| Old bot: opening range 30 min, +₹500 / −₹500 | 1,516 | 50% | −₹89 | 0 of 10 | about −₹1.35 lakh over 9.7 years |
| Any rule with a fixed target | 13,000+ configs | | | | only 3.7% of them made money |
| **FIRST15: first 15 min ≥ 0.3%, trend agrees, SL ₹750, no target, exit 2:45** | 426 | 21% | **+₹313** | 9 of 10 | about ₹1,140 a month; 2023-26 about ₹1,450 a month |
| Same, SL ₹500 | 426 | 15% | +₹192 | 7 of 10 | weaker in 2023-26 |
| 5x intraday equity, ₹1L exposure, +₹500 / −₹500 | 1,752 | 45% | −₹94 | 0 of 10 | Nifty used as a stand-in for large bluechips |

FIRST15 checks:
- Bigger first moves give better results (0.15% → 0.4%), a smooth pattern rather than one lucky setting.
- Picked-on-2017-22 rules from the grid were positive in 2023-26 only 46% of the time overall; FIRST15 was one of
  the few that held up.
- Without any option model, in plain Nifty points with a 20-point stop: +10.7 points per trade vs ~2.3 points of
  cost (t = 3.3).
- Still positive with costs of ₹150, and with option volatility ±20%; still positive after removing its best 2% of trades.
- The bot's own code and the research rule picked the same trades on all 236 trading days of 2026.

FIRST15 risks:
- Only 45% of months are positive; 12-month windows are positive 84% of the time, 6-month windows 72%.
- Worst month −₹6,720, worst drop −₹20,821, worst losing run 24 trades.
- Profits come from a few big trend days (biggest single trade about +₹24,000 on 13 Mar 2024).
- 2022 lost about ₹8,400.

1 Oct – 17 Dec 2026: FIRST15 about +₹10,100 on 13 trades (2 big wins, 11 stop-losses); the old rule about +₹250.

Past results don't guarantee future ones.

## Exit choice for FIRST15 (stop-loss ₹750)

| Exit | Wins | Avg per month | Profitable months | Worst drop |
|---|---|---|---|---|
| Target ₹500 | 71% | +₹190 | 54% | −₹9,520 |
| **Target ₹750 (bot default)** | **65%** | **+₹467** | **62%** | **−₹7,560** |
| Target ₹1,000 | 55% | +₹456 | 60% | −₹11,410 |
| No target, exit 2:45 | 21% | +₹1,141 | 45% | −₹20,821 |

With the ₹750 target: 2-month periods profitable 67% of the time, 3-month 72%, 6-month 79%, 12-month 91%.
No version out of ~25,600 was profitable in every month; the best reached about 65% of months.
17 Oct – 17 Dec 2026 (9 trades): −₹4,560 with the ₹750 target.

## Risk rating in the BUY message (FIRST15, ₹750 / ₹750)

Tested: expiry day, size of the first move, gap direction, big gaps, day of week, CALL vs PUT, market volatility.
Only market volatility (20-day realised volatility of Nifty) gave the same answer in 2017-21 and 2022-26:

| Volatility | Rating | Trades | Wins | Avg per trade (2017-21 / 2022-26) |
|---|---|---|---|---|
| under 12% | 🟢 LOW | 145 | 71% | +₹226 (+184 / +258) |
| 12-18% | 🟡 MEDIUM | 153 | 63% | +₹111 (+148 / +68) |
| 18% and above | 🔴 HIGH | 128 | 59% | +₹39 (+64 / 0) |

Skipping HIGH days: average per trade +₹128 → +₹167, worst drop −₹7,560 → −₹6,720.

## Candlesticks, sessions and the 3 PM rule (18 Dec 2026, research/patterns.py, lasthalf*.py)

- 10 classic candlestick signals (engulfing, hammer/shooting star, three soldiers/crows, inside-bar breakout,
  marubozu; 5-min and 15-min) as their own trades: all lost money in 2017-22, 2023-24 and 2025-26.
- Candle-shape, gap, previous-day and weekday filters on the 9:30 rule: no steady improvement.
- Measuring the morning move from yesterday's close instead of today's open: worse.
- **3 PM rule** (≥0.8% from yesterday's close at 3:00, SL ₹500, no target, sell 3:15): 686 trades, 41% wins,
  avg +₹195, +₹1,144 a month (2017-22 +₹1,302, 2023-24 +₹1,018, 2025-26 +₹813), worst drop −₹10,648,
  positive in 9 of 10 years; still positive with ₹150 costs and on non-expiry days alone. Plain Nifty points with a
  20-point stop, 3:00 to 3:25: +5.0 points per trade, t = 5.1.
- 9:30 rule + 3 PM rule: about 9.5 trades a month, 50% wins, +₹1,611 a month, 68% of months positive,
  positive in all 10 years (2026: +₹15,471), worst drop −₹11,968.

## Real option prices check (18 Dec 2026)

Replayed every live-rule signal on REAL 1-minute Nifty option prices instead of the Black-Scholes model.
Sources: thetrademarkk/india-index-options-1m (May 2021 - Jul 2026) and, as an independent check,
rissin/nse-options-intraday (Oct 2024 - Jul 2026). Per-trade prices agreed (correlation 0.975).
Scripts: research/real/ (make_candidates.py, real_replay.py run by the "Real option price replay" workflow,
real_analyze.py). Only per-trade results are saved (research/real/out/), never raw prices.

Same trades, 1 lot, after ₹90 costs, May 2021 - Jul 2026:

| Rule | Model ₹/month | Real, bought at 9:30:00 / 3:00:00 exactly | Real, bought 1 minute later |
|---|---|---|---|
| 9:30 rule (SL 750, target 750) | +518 | +89 (win 58%, drop -9,000) | -413 |
| 3 PM rule (SL 500, sell 3:15) | +877 | +50 (win 31%, drop -14,585) | -314 |

- The model overstated profit by ₹130-210 per trade. Real option prices are jumpier than the model, so stops
  are hit far more often (3 PM rule: 65% of trades stopped out inside 15 minutes).
- 3 PM rule: from 2021 Nifty moved our way only ~1 point on average between 3:00 and 3:15, and the option
  lost ~0.9 points on average even with no stop. The late-day effect is weak on Nifty in this period.
- Report ideas tested on real prices (volatility-scaled trigger, active-morning filter, expiry-day split,
  3:10 persistence entry, other SL/target/exit times, ATM instead of 1-ITM): none was positive in both
  2021-23 and 2024-26 with a realistic (1-minute) entry.
- Verdict: no dependable edge for either rule. Do not trade them with real money; paper alerts only.

## Rule search on real option prices (18 Dec 2026)

grid_real.py (runner) -> P&L for every day x 9 entry times x direction x 36 exit plans (1-ITM buy), debit spreads,
short iron flies (W 200/300), all with a 1-minute-late entry and costs (₹90 / ₹180 / ₹360).
search_real.py tested 56,640 rules (momentum/reversal, open or previous-close reference, 6 thresholds, day
filters). Selection fixed in advance: positive in 2021-22 AND 2023-24, t >= 2.5, neighbours positive; then 2025-26.

- Base rate: only 7.9% of all rules were positive over 2021-24; 12.4% over 2025-26.
- 30 survivors, almost all ONE family: expiry day, ~2 PM, momentum from today's open. No iron fly, no reversal,
  no morning rule survived.
- Best pre-selected rule: expiry day, at 14:00 if |Nifty - open| >= 0.5%, buy 1-ITM in that direction ~14:01,
  no stop, target ₹1,500, sell at 15:00 latest. Real prices May 2021 - May 2026: 92 trades, 71% wins,
  avg ₹553/trade after costs, worst ₹-3,639, drop ₹-4,567; 2021-22 ₹725, 2023-24 ₹523, 2025-26 ₹364.
  Second source (Upstox, Oct 2024 - Jun 2026): same result (₹363/trade, 33 trades).
- Red flags: entry 14:15 loses in every period and 13:00 loses (13:15 and 13:45 positive) -> timing-fragile;
  any stop of ₹1,000 kills it (needs no stop; single losses ₹3-5k); 2 minutes late -> 2025-26 only ₹103/trade;
  only 10 trades in the Tuesday-expiry era; 2025-26 t-stat ~1.2 (not significant alone).
- Verdict: weak, fragile, not fit for real money. At most a paper-only watch.

## Option SELLING on real prices (18 Dec 2026)

sell_grid.py (runner): short straddles/strangles with per-leg stops (15-50% or none), optional stop-to-cost,
optional ±400 wings, 9 entry times, 3 exits; plus selling one option on a direction signal. 18,540 rules.
Costs ₹90 per leg. Stops trigger on bar highs (SL-M) and fill at the stop or a worse gap open.
Base rate: 36.8% of rules positive over 2021-24. Survivors (t >= 2.5, stable neighbours): 179; 92% of them were
positive in the untouched 2025-26 (base rate 41.6%) -> real out-of-sample evidence.

Best: EXPIRY DAY 9:20 short ATM straddle (the public "9:20 straddle"), 40% stop on each leg, when one leg stops
move the other leg's stop to its entry price, exit 15:10.
- 260 expiry days May 2021 - May 2026: avg ₹875/day after costs, win 60%, worst day ₹-4,058, worst drop ₹-10,769,
  ₹3,667/month average (median month ₹2,750), 77% of months positive, worst month ₹-4,787.
- 2021-22 ₹862, 2023-24 ₹855, 2025-26 ₹916 per day. Tuesday-expiry era (38 days): ₹723.
- Neighbours: stops 30-50% all positive; 9:16 entry ₹605; 9:30 entry only ₹234 (be on time); strangle ±100 ₹363.
- Same rule on NON-expiry days: ₹-11/day (no edge). The edge is expiry-day time decay.
- With ±400 hedge wings (lower margin): ₹449/day, ₹1,876/month, worst day ₹-5,028, drop ₹-15,870.
- Needs margin: naked ~₹1.1-1.4 lakh per lot plus the expiry-day 2% ELM; hedged much less (check Groww).

## 21 Dec 2026: 9:30 PUT trade stopped out in 3 minutes -> PUT signals switched off

Live paper trade: BUY 25650 PE at ₹121.60 (first 15 min −122 pts), stop hit at 9:33 (−₹1,000).
Real-price history of the 9:30 rule (SL ₹1,000, no target, bought 1 minute late, May 2021 - Jul 2026):
- 24% of trades stop out within 5 minutes, like today; that alone is normal for the rule.
- Direction is the split that holds: CALL 73 trades, avg +₹490 (2021-23 +₹365, 2024-26 +₹599, worst drop −₹8,802);
  PUT 125 trades, avg −₹232 (2021-23 −₹448, 2024-26 +₹10, drop −₹35,270). PUTs were negative at thresholds 0.2/0.3/0.4%,
  with or without the EMA filter, and with every stop/target tested; CALLs positive in each no-target variant.
- Other splits (risk level, gap, weekday, days to expiry, move size) flip sign between the halves: not used.
- Caveat: 2021-26 was a rising market; CALL-only could suffer in a long bear market. The 2 PM expiry rule is fine
  both ways (CALL +₹637, PUT +₹501 a trade), so it keeps both directions.

## 21 Dec 2026: small ₹300-target trades on real prices

grid_real.py with GRID_TG=300,500 and stops 300/500/750/1000/none (53,080 rules, 1-minute-late entry, ₹90 costs).
- Only 1.3% of rules were positive over 2021-24 (6% in 2025-26). ₹300 targets win often (up to ~76%) but charges take
  a third of each win, so break-even needs 65% (stop ₹300) to 84% (stop ₹1,000) wins. Following a 0.3% move at
  9:30/10:00/11:00/13:00 with a ₹300 target lost ₹96-143 a trade in every version.
- The only survivors were again the expiry-day 2 PM rule, which does better with its ₹1,500 target.

## 23 Dec 2026: the Nifty expiry-day rules, unchanged, on SENSEX expiry days (out-of-sample index)

sensex_expiry.py: real 1-minute SENSEX option prices, 144 expiry days Aug 2023 - May 2026, lot 20, 100-pt strikes.
- 2 PM rule (14:00, >= 0.5%, no stop, target ₹1,500, +60 min): 48 trades, 62% wins, avg +₹135 after ₹90 costs
  (to 2024 ₹119, 2025-26 ₹152); 2 minutes late +₹50; worst ₹-4,779. Same sign as Nifty but far thinner -> not traded.
- 9:20 straddle (40% stop per leg, stop-to-cost, exit 15:10): avg +₹498 a day after ₹180 costs, 49% wins
  (to 2024 ₹629, 2025-26 ₹366), worst ₹-4,407, drop ₹-15,029. Confirms the straddle pattern on a second index.
  Still needs straddle margin (about ₹1.5 lakh), so it stays a "later" rule.

## 23 Dec 2026: swing trading, Rs 15,000 cash (research/swing/)

570 rules (dip buying, breakouts, trend, monthly momentum) on 5 ETFs and 55 large stocks, daily Yahoo data, next-day-open
entry, delivery costs (~Rs 92 round trip on Rs 15,000, ~Rs 47 on Rs 5,000). Chosen on 2010-18 and 2019-22, tested on 2023-26.
- ETFs: 0 of 228 rules beat simply holding the ETF list in both selection periods.
- Stocks: 23 of 342 beat holding the same stocks in both, but in 2023-26 none beat it, nor the Nifty ETF (median Rs 44/month
  vs Rs 133). The stock list is today's large caps, which flatters the stock results.
- Holding the Nifty ETF: Rs 133 / 197 / 133 a month on Rs 15,000 (worst drops -27% / -36% / -15%), before costs.
- Verdict: no swing rule added to the bot.
