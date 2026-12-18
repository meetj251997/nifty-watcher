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
