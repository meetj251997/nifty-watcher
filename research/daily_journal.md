# Daily journal (paper trading)

One entry per trading day, written after the 3:30 PM close by the daily review. It records what each rule did,
the result, anything broken, and a one-line market note. It builds evidence only: rules are changed in the
monthly re-check or when Meet approves a change, never because of one day.

## 2026-12-21 (Mon)

- **9:30 rule: TRADE, stop-loss.** First 15 min −122 pts (about −0.47%), below the 20-EMA, so a PUT signal. The
  CALL-only change went in at 1:35 PM (commit e946a35), so PUTs were still allowed at 9:30. GET READY at 9:22
  named 25700 PE. Nifty kept falling, so the BUY at 9:30 was the next strike: 25650 PE (22 Dec) at ₹121.60,
  stop ₹106.25. Stop hit at 9:33. Booked −₹1,000 (−₹1,050 after charges).
  - The put fell 20% in 3 minutes. That points to a quick Nifty bounce right after 9:30. I had no minute data
    to measure it. Nifty then fell for the rest of the day (close 25,553), so the direction was right but the
    stop came first.
  - Normal for the rule: on real prices it wins about 1 in 4, and 24% of trades stop out within 5 minutes.
    PUT signals averaged −₹232 a trade (2021-26), which is why they are now skipped. Under the rules in force
    from tomorrow, this signal would be "PUT skipped".
- **2 PM expiry rule: no trade, not expiry day.** The weekly expiry is Tue 22 Dec. The morning run started
  the afternoon run at 9:34. It logged "not expiry day (22-Dec-2026)" and stopped, which is correct.
- **Runs:** cron-job.org started the morning run at 9:05:13 IST. Alerts: "on" at 9:14, GET READY at 9:22,
  BUY at 9:30, SL at 9:33, summary at 9:33. Run ended at 9:34 with results.csv pushed. No errors and no
  failed runs.
- **Notes (nothing broken; no action needed unless Meet wants the text fix):**
  - The BUY alert's risk line still says "MEDIUM: 63% wins, avg +₹111 a trade". Those numbers come from the
    old ₹750/₹750 model backtest (F15_RISK in nifty_watcher.py). On real prices the current no-target rule
    wins about 25%, and RESULTS.md says the risk-level split is not reliable. This is a misleading message
    line, not a rule. Fixing the text needs Meet's OK.
  - Stop fill: the paper P&L books exactly −₹1,000. The last price the bot saw was ₹97.45, below the ₹106.25
    stop. Selling at ₹97.45 would have lost about ₹1,570 on 65 qty. In fast moves a real SL order may fill
    worse than the paper result.
  - The NSE option chain gave a 403 once, at 9:34 in the afternoon run. The fallback worked, but watch for it
    at 2 PM tomorrow (first expiry day under the 2 PM rule). Without NSE the result would be "estimated".
  - cron-job.org also fires on weekends (runs on Sat 19 and Sun 20 Dec). The bot exits in about 30 s
    ("Weekend: nothing to watch"). Harmless.
- **Live paper scorecard:** 4 trades in 9 days, 2 wins, 2 losses, net −₹450.
- **Market:** Nifty opened flat near 25,730 and slid all day "without any recovery". It closed at 25,553,
  −0.68% (−174.85 pts), near its low. Causes: PSU banks −4.4% (Bank of Maharashtra cyber incident),
  an Adani Enterprises block deal, Brent near $90, the dollar index above 106, US 10-year near 5%. India VIX
  was up about 5% to 14.1 mid-morning.
  Sources: [Upstox market wrap](https://upstox.com/news/market-news/stocks/market-wrap-dec-21-sensex-closed-376-pts-lower-nifty-50-ends-at-25-553-adani-enterprises-leads-pack-of-losers/article-205392/),
  [Univest intraday](https://univest.in/blogs/nifty-50-today-21-december-2026-index-slips-adani-enterprises-psu-banks-drag-hal-rallies),
  [HDFC Sky on India VIX](https://hdfcsky.com/news/india-vix-jumps-5-08percent-as-psu-bank-sell-off-and-rising-crude-prices-weigh-dec-21-2026).

## 2026-12-22 (Tue, weekly expiry)

- **9:30 rule: no trade, PUT skipped.** First 15 min −105 pts (about −0.41%, threshold 0.3%), below the 20-EMA,
  so a valid PUT signal. Skipped by the CALL-only rule in force since 21 Dec. Correct.
  - Nifty kept falling after 9:30 (low 25,248 around midday) and then recovered most of it. Skipped PUTs are not
    shadow-tracked (no row in shadows.csv), so what the skip saved or cost today is unknown.
- **2 PM expiry rule: TRADE, time exit, loss.** Tuesday expiry detected. At 2:00 Nifty was −0.77% from today's
  open (needs 0.5%), so it bought 1-ITM in that direction: 25400 PE (22 Dec expiry) at ₹31.10, target ₹54.20,
  no stop. Nifty bounced, the put went out of the money and was sold at 3:00 at ₹4.15.
  Booked −₹1,752 (−₹1,802 after charges). Check: (4.15 − 31.10) × 65 = −₹1,751.75.
  - What happened: the signal measures the drop from the open, but by 2:00 Nifty (about 25,350-25,375, worked out
    from the strike the bot picked) was already about 100-125 pts off its low. The bounce went on: Nifty was
    above 25,400 by 3:00 and closed at 25,465. An expiring put loses value fast once out of the money (−87%).
  - Normal for the rule: on real prices (May 2021 - May 2026) it won 71% of 92 trades, avg +₹553, worst −₹3,639,
    so about 3 in 10 trades lose and there is no stop. Today is an ordinary loss, about half the worst one. It is
    the rule's first live paper trade: one result says nothing about the rule. Known weak points (RESULTS.md):
    only 10 Tuesday-expiry trades in the test, 2025-26 avg ₹364, not significant alone. No change.
- **Runs:** cron-job.org started the morning run at 9:05 IST. Alerts: "on" at 9:14, "PUT skipped" at 9:30,
  summary at 9:30. Run ended at 9:31 with results.csv pushed and started the afternoon run at 9:31. Afternoon run:
  GET READY at 1:55, BUY at 2:00, SELL at 3:00, summary at 3:00, results.csv pushed at 3:00. Both runs succeeded.
- **Notes (nothing broken; no action needed):**
  - Entry and exit prices came from the NSE option chain (estimated = no). Yesterday's watch item (NSE failing at
    2 PM) did not happen. NSE gave one 404 at 9:31 (redirected to a "not found" page); later calls worked.
  - Yahoo returned "^INDIAVIX possibly delisted" once at 9:15. Same blip on 18 Dec. Neither current rule uses VIX.
  - GET READY at 1:55 named 25450 PE; the BUY at 2:00 was 25400 PE because Nifty slipped a few points (same as
    21 Dec at 9:30). Someone following along live has to switch strike at 2:00.
- **Live paper scorecard:** 5 trades in 10 days, 2 wins, 3 losses, net −₹2,252. 2 PM rule 0/1 (−₹1,802).
- **Market:** Nifty fell from Monday's 25,562.55 to 25,454.80 by 9:30 and to a low of 25,247.85 (−1.23%) around
  midday (25,283 at 12:54 PM), then recovered to close at 25,465, −0.38%. Causes cited: profit-booking in
  heavyweights, weak Asia (KOSPI −2.2%), crude rebound, higher US yields, FII selling (₹9,430 cr sold on Monday).
  Nifty Bank −2.1%, Pharma +0.8%.
  Sources: [Upstox market wrap](https://upstox.com/news/market-news/stocks/nifty-50-loses-1-2-sensex-tumbles-over-1-100-points-on-dec-22-5-key-reasons-behind-the-market-wide-selloff/article-205455/),
  [Upstox midday](https://upstox.com/news/market-news/stocks/sensex-drops-1-000-pts-nifty-50-below-25-300-in-noon-deals-syrma-sgs-welspun-corp-ptc-ind-among-buzzing-stocks/article-205444/),
  [Kotak Neo early trade](https://www.kotakneo.com/news/market-news/stock-market-update-22-december-2026-sensex-fell-over-400-pts-nifty-50-drops-close-to-25450-in-early-trading/).

## 2026-12-23 (Wed)

- **9:30 rule: no trade, move too small.** First 15 min +33 pts (about +0.13%; needed 76+ pts either way,
  0.3%). The 9:30 alert said "No trade today. Done for today." Correct. Nifty opened lower (gap down from
  Tuesday's 25,465.20) and climbed a little in the first 15 minutes. HDFC Sky had it at 25,425.45 at 9:28, so the
  open was about 25,390, worked out from the bot's +33. The day was too quiet for the rule: close +0.24%.
- **2 PM expiry rule: no trade, not expiry day.** The morning run started the afternoon run at 9:31. It
  logged "today is not expiry day (29-Dec-2026)" and stopped. Correct.
- **Result:** no paper trade today. ₹0.
- **Runs:** cron-job.org started the morning run at 9:05:15 IST. Alerts: "on" at 9:14, "no trade" at 9:30,
  summary at 9:30. Run ended at 9:31 with results.csv pushed (commit aa0e0f6). Afternoon run 9:31-9:31. Both runs
  succeeded. No errors, no NSE or Yahoo warnings in either log.
- **Notes (nothing broken; no action needed):**
  - GitHub warns that actions/checkout@v4 and actions/setup-python@v5 target Node.js 20, now forced onto
    Node.js 24. The runs work. It is housekeeping for later, not a fault. Workflow not changed.
  - Fri 25 Dec is an NSE holiday (Christmas). cron-job.org will still start the run. Expect a "📅 No Nifty data
    for today. Market holiday" alert around 9:40 and a HOLIDAY row in results.csv. That is normal.
  - Next weekly expiry: Tue 29 Dec. That is the next day the 2 PM rule can trade.
- **Live paper scorecard:** 5 trades in 11 days, 2 wins, 3 losses, net −₹2,252. Unchanged from yesterday.
  9:30 trades 2/4 wins, avg −₹112. Those 4 include the PUT trades taken before the CALL-only rule. 2 PM rule
  0/1 (−₹1,802). Far too few trades to judge either rule.
- **Market:** after an early intraday selloff, Nifty recovered in the closing auction to end at 25,526, +0.24%.
  It was down about 0.2% at 10 AM. Weights: IT (Nifty IT about −1% after the US House passed chip
  export-control legislation and the Nasdaq fell 1.08%), caution before US PCE inflation data, Brent near $91-93.
  Realty, auto and PSU banks gained. India VIX about 13.5 early in the day.
  Sources: [Upstox market wrap](https://upstox.com/news/market-news/stocks/market-wrap-dec-23-nifty-50-ends-at-25-526-sensex-closes-130-points-higher-cipla-eternal-lead-top-gainers/article-205548/),
  [HDFC Sky early trade](https://hdfcsky.com/news/bse-nse-sensex-december-23-2026-open-report-sensex-nifty-open-lower-as-oil-us-inflation-test-keep-investors-cautious),
  [Kotak Neo 10 AM update](https://www.kotakneo.com/news/market-news/stock-market-update-23-december-2026-sensex-fell-over-150-points-nifty-50-drops-close-to-25400-in-early-trading/).

## 2026-12-24 (Thu)

- **9:30 rule: no trade, move too small.** First 15 min −28 pts (about −0.11% from the 25,490.45 open; needed
  76+ pts, 0.3%). It was also a down move, so even a bigger one would have been a PUT and skipped. The 9:30
  alert said "no trade today (move too small)". Correct. After 9:30 Nifty kept sliding (25,442 at 9:39,
  25,303 at 11:00) and closed near the low. Had the rule fired as a CALL it would have lost; that is hindsight,
  not a signal.
- **2 PM expiry rule: no trade, not expiry day.** The morning run started the afternoon run at 9:31. It
  logged "today is not expiry day (29-Dec-2026)" and stopped. Correct.
- **Result:** no paper trade today. ₹0.
- **Runs:** cron-job.org started the morning run at 9:05:16 IST. Alerts: "Bot on" at 9:14, "no trade" at 9:30.
  Run ended at 9:31 with results.csv pushed (commit 4f41a30). Afternoon run 9:31-9:31. Both runs succeeded.
- **Notes (nothing broken; no action needed):**
  - First live day of the new short alert format (commit 0c2f852, 23 Dec evening). Both alerts went out as
    Telegram HTML with no "rejected the formatting" or send-error warnings. No 9:30 summary message today. That
    is by design now ("no summary on no-trade days"), not a missing alert.
  - Yahoo returned "^INDIAVIX possibly delisted" once at 9:15 (03:45 UTC). Third time (18, 22, 24 Dec). Neither
    current rule uses VIX. Worth a look in the monthly re-check if it keeps happening.
  - Node.js 20 deprecation warning for actions/checkout@v4 and actions/setup-python@v5 still shows. Housekeeping.
  - Fri 25 Dec is an NSE holiday (Christmas). Expect a "No Nifty data for today. Market holiday" alert and a
    HOLIDAY row. Next weekly expiry: Tue 29 Dec.
- **Live paper scorecard:** 5 trades in 12 days, 2 wins, 3 losses, net −₹2,252. Unchanged. 2 PM rule 0/1
  (−₹1,802). No trade yet under the CALL-only 9:30 rule. Far too few trades to judge either rule.
- **Market:** Nifty opened 35 pts lower at 25,490.45, slid through the morning and closed at 25,280.40, −245.60
  (−0.96%); Sensex 82,179.20, −786. Cited: stronger-than-expected US inflation data keeping Fed rate-rise fears
  alive, thin pre-Christmas volumes. IT, FMCG, auto and realty led the fall; banks held up best (Tech Mahindra,
  BEL, HUL top losers). Payments stocks fell early (Mobikwik −4%, Pine Labs −3%) after the UPI MDR start was
  deferred.
  Sources: [Nation Press close](https://www.nationpress.com/business/sensex-sheds-786-as-us-rate-fears-bite),
  [Business Upturn 11 AM](https://businessupturn.com/finance/stock-market/nifty-50-falls-0-87-to-25-302-85-down-about-240-points-at-days-low-sensex-slips-0-79/),
  [Univest early trade](https://univest.in/blogs/sensex-falls-150-points-nifty-near-25450-gift-nifty-muted-mobikwik-pine-labs-drop-mdr-deferred-december-24-2026),
  [India TV opening](https://www.indiatvnews.com/business/markets/24-december-2026-stock-market-updates-sensex-in-green-nifty-near-25-500-amid-positive-global-cues-2026-12-24-1062698).

## 2026-12-25 (Fri, NSE holiday: Christmas)

- **Market closed.** NSE and BSE were shut for Christmas. Trading resumes Mon 28 Dec.
- **9:30 rule: no trade, market holiday.** The bot found no market data. It sent "📅 No market data today
  (holiday?)" at 9:40, as expected, and closed the day at 10:15 by design. It logged a HOLIDAY row in
  results.csv (commit ac0882f).
- **2 PM expiry rule: no trade, not expiry day.** The morning run started the afternoon run at 10:16. It
  logged "today is not expiry day (29-Dec-2026)" and stopped. Correct.
- **Result:** no paper trade. ₹0.
- **Runs:** cron-job.org started the morning run at 9:05:15 IST. "Bot on" alert at 9:14, holiday alert at 9:40.
  The run ended at 10:16. That is later than the usual 9:31 because the holiday path waits until 10:15. Afternoon
  run 10:16-10:16. Both runs succeeded. No errors. No Yahoo "^INDIAVIX possibly delisted" warning today.
- **Notes (nothing broken; no action needed):** the Node.js 20 deprecation warning still shows. It is
  housekeeping only. Next weekly expiry: Tue 29 Dec, the next day the 2 PM rule can trade.
- **Live paper scorecard:** unchanged. 5 trades in 12 trading days, 2 wins, 3 losses, net −₹2,252. No trade yet
  under the CALL-only 9:30 rule. 2 PM rule 0/1 (−₹1,802). Far too few trades to judge either rule.
- **Market:** holiday, no trading.
  Sources: [Kotak Neo holiday note](https://www.kotakneo.com/news/market-news/stock-market-holiday-2026-nse-bse-closed-on-december-25-for-christmas-december-trading-schedule/),
  [Outlook Business](https://www.outlookbusiness.com/markets/nse-bse-shut-today-for-christmas-check-full-2026-stock-market-holiday-list).

## 2026-12-28 (Mon)

- **9:30 rule: no trade, PUT skipped.** First 15 min −102 pts, about −0.40% from the open (needed 0.3%, about
  76 pts), and Nifty was below its 20-EMA, so it was a full PUT signal. The rule is CALL only since 21 Dec, so the
  bot skipped it on purpose and sent "⏸ 9:30: no trade today (PUT skipped)". Correct. After 9:30 Nifty climbed
  (about 25,228 at 10:16, 25,353 at 11:18) and closed near 25,391, roughly 200 pts above the 9:30 level. A PUT
  bought at 9:30 would very likely have hit its ₹1,000 stop within the first hour. That is hindsight: PUTs are
  not shadow-tracked (no row in shadows.csv), so the exact saving is unknown. It fits the research reason for
  dropping PUTs, but one day proves nothing.
- **2 PM expiry rule: no trade, not expiry day.** The morning run started the afternoon run at 9:31. It logged
  "today is not expiry day (29-Dec-2026)" and stopped. Correct.
- **Result:** no paper trade today. ₹0.
- **Runs:** cron-job.org started the morning run at 9:05:15 IST. Alerts: "🟢 Bot on · Mon 28 Dec" at 9:14,
  "PUT skipped" at 9:30. No 9:30 summary, by design on no-trade days. Run ended at 9:31 with results.csv pushed
  (commit 35278c5). Afternoon run 9:31-9:31. Both runs succeeded. Sun 27 Dec: the weekend run exited in about
  30 s ("Weekend: nothing to watch"), as before. A separate, manually started "Swing trading test" research
  workflow ran at 1:35 PM (commit c509322). It does not touch the bot.
- **Notes (nothing broken; no action needed):**
  - Yahoo logged "^INDIAVIX possibly delisted" once at 9:15. Fourth time in the journal (18, 22, 24, 28 Dec).
    Neither current rule uses VIX. Still a monthly re-check item, not a fault.
  - Node.js 20 deprecation warning for actions/checkout@v4 and actions/setup-python@v5 still shows. Housekeeping.
  - Tomorrow, Tue 29 Dec, is the weekly expiry and also the December monthly expiry. The 2 PM rule can trade if
    Nifty is 0.5% or more from its open at 2:00.
- **Live paper scorecard:** unchanged. 5 trades in 13 trading days, 2 wins, 3 losses, net −₹2,252. No trade yet
  under the CALL-only 9:30 rule. 2 PM rule 0/1 (−₹1,802). Far too few trades to judge either rule.
- **Market:** Nifty slipped early on bank cyber-incident news (Bank of India −3.3% and paused some fund-transfer
  services, Axis −1.3%, PSU banks −1.3%), crude near $91 and weak Asia (new US chip curbs on China), with a low
  near 25,190 around 9:20. It recovered from late morning, led by IT (+0.92%), realty and private banks (ICICI,
  Kotak), and closed at 25,390.65, +110.25 (+0.44%); Sensex 82,519.50, +340.30. Breadth was weak (1,404 up,
  2,256 down). India VIX about 13.5 (+6.9%) early, ahead of the monthly expiry. Yes Bank +7.7% on a reported
  SMBC plan to raise its stake to 51%. Sources disagree on the open (25,226 vs 25,281).
  Sources: [DSIJ closing bell](https://insights.dsij.in/dsijarticledetail/closing-bell-nifty-gains-110-points-sensex-rises-340-points-it-realty-and-banking-stocks-lead-rally-61245),
  [HDFC Sky open report](https://hdfcsky.com/news/bse-nse-sensex-december-28-2026-open-report-sensex-nifty-open-lower-as-banking-stocks-oil-drag),
  [Angel One Sensex intraday](https://angelone.in/news/market-updates/bse-sensex-index-climbs-above-82-500-mark-in-intraday-on-december-28-2026-adani-ports-lead-while-shriram-finance-falls),
  [HDFC Sky 3:30 PM movers](https://hdfcsky.com/news/nifty-50-top-gainers-losers-december-28-2026-at-3-30-pm).

## 2026-12-29 (Tue, weekly + December monthly expiry)

- **9:30 rule: no trade, move too small.** First 15 min −71 pts, about −0.28% from the open (needed 0.3%, about
  76 pts). It was a down move, so it would have been a skipped PUT anyway. The bot sent "⏸ 9:30: no trade today
  (move too small)". Correct. No row in shadows.csv.
- **2 PM expiry rule: TRADE, target hit, win.** Tuesday expiry detected. At 2:00 Nifty was −0.69% from today's
  open (needs 0.5%), so it bought 1-ITM in that direction: 25300 PE (29 Dec expiry) at ₹65.10, target ₹88.20,
  no stop, max loss ₹4,232. Nifty kept sliding, the put reached the target and the bot said sell at 2:16 PM.
  Booked +₹1,500 (+₹1,450 after charges). Check: (88.20 − 65.10) × 65 = ₹1,501.50.
  - Booking: the first price seen above the target was ₹94.45 (prices are checked every 20 s). The bot books
    exactly ₹1,500, as if a limit sell at ₹88.20 had filled. That is the conservative choice and matches the test.
  - What happened next: Nifty was about 25,226 at 2:00 (worked out from the −0.69% and the strike picked) and
    25,181.60 at 2:18 PM (−0.82% on the day, near the day's low). It then bounced about 93 pts to close at
    25,274.85. At the close the 25300 PE was worth only its intrinsic ₹25.15, well below the ₹65.10 entry.
    The 3:00 price is not in any source, so the rule's own 3:00 exit can't be checked. Even so, the target
    clearly locked in the gain near the low. That is hindsight for one day, not evidence for a bigger target or
    a later exit.
  - Normal for the rule: on real prices (May 2021 - May 2026) it won 71% of 92 trades, avg +₹553, worst −₹3,639.
    A win is almost always this exact shape: target hit within the hour for +₹1,500 gross. PUT side in the test:
    +₹501 a trade. Live it is now 1 win, 1 loss (−₹1,802 on 22 Dec), net −₹352. Two trades say nothing yet.
    No change.
- **Runs:** cron-job.org started the morning run at 9:05:15 IST. Alerts: "🟢 Bot on · Tue 29 Dec" at 9:14,
  "move too small" at 9:30. Run ended at 9:31 with results.csv pushed (commit dca2f47) and started the afternoon
  run at 9:31. Afternoon run: GET READY at 1:55, BUY at 2:00, target SELL at 2:16, summary at 2:16 ("Today
  +₹1,450 after charges · Total −₹802 (6 trades)"), results.csv pushed at 2:16 (commit 46440b5). Both runs
  succeeded. Entry and exit prices are from the option chain (estimated = no).
- **Notes (nothing broken; no action needed):**
  - GET READY at 1:55 named 25250 PE; the BUY at 2:00 was 25300 PE. Nifty sat right at the 25,225 strike
    boundary and edged a few points up between 1:55 and 2:00. This is the third time the heads-up strike
    differed from the bought strike (21 Dec 9:30, 22 Dec 2 PM, today). Not a bug: the heads-up is a guess
    1-5 min early. Anyone following live must use the 2:00 alert's strike. Worth a look in the monthly re-check
    (wording of the heads-up only, not the rule).
  - No "^INDIAVIX possibly delisted" warning today. Node.js 20 deprecation warning for actions/checkout@v4 and
    actions/setup-python@v5 still shows (housekeeping).
  - Next expiry: Tue 5 Jan 2027.
- **Live paper scorecard:** 6 trades in 14 trading days, 3 wins, 3 losses, net −₹802. No trade yet under the
  CALL-only 9:30 rule (5 days since the switch). 2 PM rule 1/2 (net −₹352). Far too few trades to judge either.
- **Market:** Nifty pre-opened near 25,401 (flat), dipped to about 25,325-25,350 in the first minutes, touched a
  high of 25,428.95, then slid through the day (25,232.85 at 12:16 PM, 25,181.60 at 2:18 PM) before a late
  bounce to close at 25,274.85, −115.80 (−0.46%); Sensex 82,181.98, −337.10 (−0.41%). Causes cited: Brent up
  about 1.3% to about $91.40 on Strait of Hormuz tanker worries, rupee near 93.63/$, high US yields, and monthly
  expiry with thin year-end volume. PSU Bank −1.5% (SBI −1.52%), Media −1.1%, Realty −0.8%; Pharma the only
  gaining sector (+0.5%). Trent +1.65%, Bajaj Auto +0.94%; BEL −3.33%, Tata Consumer −2.58%. Breadth weak
  (1,527 up, 2,127 down; 14 of 50 Nifty stocks up). India VIX close not reported (13.21, +2.0% at 9:41 AM).
  Sources disagree on the 10:00 AM level (25,411 vs 25,350 at 10:17); no source gives the official open or low.
  Sources: [DSIJ closing report](https://insights.dsij.in/dsijarticledetail/nifty-falls-116-points-sensex-drops-337-points-as-crude-oil-crosses-usd-91-rupee-weakness-weighs-on-sentiment-61266),
  [Angel One gainers/losers](https://www.angelone.in/news/market-updates/top-gainers-and-losers-on-december-29-2026-trent-and-bajaj-auto-gain-while-bel-drops-over-3),
  [Punjab Kesari / ANI close](https://english.punjabkesari.com/business/sensex-closes-337-points-down-nifty-falls-0-46-as-rising-crude-and-rupee-depreciation-drag-markets),
  [Business Standard live blog](https://www.business-standard.com/markets/news/stock-market-live-december-29-nse-bse-sensex-today-nifty50-gift-nifty-us-cuba-deal-ipo-today-126122900058_1.html),
  [DSIJ 10:30 AM](https://insights.dsij.in/dsijarticledetail/sensex-falls-39-points-nifty-50-trades-below-25350-auto-and-pharma-stocks-gain-61255).

## 2026-12-30 (Wed)

- **9:30 rule: TRADE, stop-loss.** First 15 min +113 pts, about +0.45% from the open (needs 0.3%, about 76 pts),
  and above the 20-EMA, so a CALL signal (the side the rule keeps). GET READY at 9:22 named 25400 CE, and the BUY
  at 9:30 was the same strike this time: 25400 CE (5 Jan expiry) at ₹225.80, stop ₹210.45, no target, sell by
  2:45, Risk 🟢 LOW. Stop hit at 10:06 AM, 36 minutes in. Booked −₹1,000 (−₹1,050 after charges).
  Check: (225.80 − 210.45) × 65 = ₹997.75.
  - Stop fill: the first price the bot saw below the stop was ₹209.05 (prices are checked every 20 s). Selling at
    that price would have lost ₹1,088.75, about ₹90 more than booked. Booking at the stop price matches the test
    (stops fill at the stop price unless the minute opened below it). A real SL-M order can fill a bit worse in a
    fast move. Second time this has shown up (21 Dec gap was much bigger, ₹97.45 vs ₹106.25).
  - Why it lost: Nifty kept rising after entry: 25,469.20 at 9:39 AM (HDFC Sky) and 25,477.70 (+0.80%) at
    10:00 AM (DSIJ), the highest level in any report. Then it turned hard, led by HDFC Bank, ICICI Bank and Kotak,
    and slid all day. For the call to lose ₹15 by 10:06, Nifty must have fallen roughly 60+ pts in a few minutes
    right after 10:00 (or the 10:00 figure in the report is a little old). No source gives minute data, and this
    workspace can't reach a price feed, so the exact turn is unverified. The bot itself shows nothing wrong (prices
    from the option chain, estimated = no). Worth a look with 1-minute data in the monthly re-check.
  - What happened next: 25,212.10 at 12:19 PM, 25,105.65 at 2:15 PM, close 25,078.65. By 2:45 Nifty was about
    300 pts below the 25400 strike, so holding without a stop would have lost several thousand rupees (estimate;
    no 2:45 option price in any source). Today the ₹1,000 stop did its job. That is one day, not evidence for or
    against the stop size.
  - Normal for the rule: on real prices (May 2021 - Jul 2026) the CALL side made about +₹490 a trade on 73 trades
    (RESULTS.md) with only about 1 win in 4. My quick count from research/real/out (79 CALL trades in that filter,
    entry at the 9:30 open, ₹90 costs): about 75% ended at the stop, and about 46% of all CALL trades were stopped
    within 40 minutes, like today. The money comes from a few big winners (median win about ₹4,400). So a
    −₹1,000 stop in the first hour is the most common single outcome. No change.
- **2 PM expiry rule: no trade, not expiry day.** Wednesday; next expiry Tue 5 Jan 2027. The afternoon run started
  at 10:07 (right after the morning run ended) and exited at once: "today is not expiry day (05-Jan-2027)". Correct.
- **Runs:** cron-job.org started the morning run at 9:05:14 IST. Alerts: "🟢 Bot on · Wed 30 Dec" at 9:14, GET
  READY at 9:22, BUY at 9:30, stop SELL at 10:06, summary at 10:06 ("Today −₹1,050 after charges · Total −₹1,852
  (7 trades)"). Run ended at 10:07 with results.csv pushed (commit be68997). Both runs succeeded.
- **Notes (nothing broken; no action needed):** no "^INDIAVIX possibly delisted" warning. Node.js 20 deprecation
  warning for actions/checkout@v4 and actions/setup-python@v5 still shows (housekeeping).
- **Live paper scorecard:** 7 trades in 15 trading days, 3 wins, 4 losses, net −₹1,852. First trade under the
  CALL-only 9:30 rule: 1 loss (−₹1,050). 2 PM rule 1/2 (net −₹352). Far too few trades to judge either rule.
- **Market:** Nifty opened higher at 25,322.30 (+47) on easing crude (Brent down about 2% to about $85-86.6),
  rose to 25,477.70 (+0.80%) by about 10:00, then reversed for the rest of the day: 25,261.45 at 12:15 PM, close
  25,078.65, −196.20 (−0.78%); Sensex 81,559.18, −622.80 (−0.76%) (NationPress and the DSIJ ticker say 81,546.42,
  −635.56). A 400-pt swing from high to close. Causes cited: rupee weakness, high US yields, thin year-end
  liquidity and caution before the Fed minutes; HDFC Bank −2.23%, ICICI Bank −1.83% and Kotak −1.88% made up about
  65% of the fall (DSIJ). Metal −2.21%, FMCG −1.82%, Financial Services −1.46%; Realty the only gainer (+0.05%) per
  DSIJ (ANI gives different sector figures: IT +0.8%, Realty +1.7%). Losers: BSE −6.30%, Shriram Finance −4.06%,
  Tata Consumer −3.52%, Hindalco −2.96%; gainers: Power Grid +2.62%, UltraTech +2.39%, Bajaj Finance +2.30%.
  Breadth very weak (899 up, 2,779 down; 462 new 52-week lows). India VIX for today not reported. No source gives
  the exact 9:15 open print time, the 9:30 level or the day's low.
  Sources: [DSIJ closing bell](https://insights.dsij.in/dsijarticledetail/closing-bell-nifty-falls-196-points-sensex-drops-623-points-metal-and-fmcg-stocks-lead-market-losses-61292),
  [Punjab Kesari / ANI close](https://english.punjabkesari.com/business/sensex-falls-623-points-nifty-slips-0-78-by-closing-as-rupee-weakness-weighs-on-investor-sentiment),
  [NationPress close](https://www.nationpress.com/business/sensex-sheds-636-nifty-clings-above-25000),
  [HDFC Sky open report](https://hdfcsky.com/news/market-open-report-today-sensex-nifty-surge-after-positive-start-as-asia-oil-lift-sentiment),
  [NewsDrum midday](https://www.newsdrum.in/business/sensex-nifty-stock-market-midday-update-december-30-2026-12963043),
  [India TV open](https://www.indiatvnews.com/business/markets/30-december-2026-stock-market-updates-sensex-adds-194-points-nifty-above-25-300-it-stocks-infosys-hcl-tech-gain-2026-12-30-1063176).

## 2026-12-31 (Thu, last trading day of 2026)

- **9:30 rule: no trade, move too small.** First 15 min +10 pts (about +0.04% from the 25,113.45 open; needed
  about 75 pts, 0.3%). No GET READY at 9:22, which is correct: that alert only goes out once the move reaches 60%
  of the trigger (about 45 pts). The 9:30 alert said "no trade today (move too small)". Correct. Nifty opened
  only 35 pts up and was flat for the first 15 minutes; the day's gain came later (+0.45% at 3:00 PM, +0.92% at
  the close). That is hindsight, not a signal.
- **2 PM expiry rule: no trade, not expiry day.** The morning run started the afternoon run at 9:31. It logged
  "today is not expiry day (05-Jan-2027)" and stopped. Correct. Next weekly expiry: Tue 5 Jan 2027.
- **Result:** no paper trade today. ₹0.
- **Runs:** cron-job.org started the morning run at 9:05:14 IST. Alerts: "🟢 Bot on · Thu 31 Dec" at 9:14,
  "⏸ 9:30: no trade today (move too small)" at 9:30. Run ended at 9:31 with results.csv pushed (commit fdfa9c5).
  Afternoon run 9:31-9:31. Both runs succeeded. No errors, no NSE or Yahoo warnings, no "^INDIAVIX possibly
  delisted" today.
- **Notes (nothing broken; no action needed):** Node.js 20 deprecation warning for actions/checkout@v4 and
  actions/setup-python@v5 still shows (housekeeping, workflow not changed).
- **Live paper scorecard:** 7 trades in 16 trading days, 3 wins, 4 losses, net −₹1,852. Unchanged. Under the
  CALL-only 9:30 rule: 1 trade, 1 loss (−₹1,050). 2 PM rule 1/2 (net −₹352). Far too few trades to judge
  either rule.
- **Market:** Nifty opened at 25,113.45 (+34.80), was flat early, then rebounded through the afternoon to close
  at 25,309.90, +231.25 (+0.92%); Sensex 82,249.19, +702.77 (+0.86%). Metal, auto, FMCG and realty up 1-2%;
  pharma −1.2% on year-end profit booking. Gainers: BSE, Hindalco, TCS, Bajaj Auto, Tata Consumer; losers:
  UltraTech, Sun Pharma, Tata Motors PV, Bajaj Finance, Titan. India VIX 13.34 (−0.37%). Rupee 93.46/$ (from
  93.68). Despite today's rise, Nifty fell about 4% in 2026, ending a 10-year run of yearly gains (Business
  Standard). No source gives the intraday high, low or breadth at the close.
  Sources: [Business Standard live/close](https://www.business-standard.com/amp/markets/news/stock-market-live-december-31-nse-bse-sensex-today-nifty50-gift-nifty-cupid-share-price-ipo-today-126123100071_1.html),
  [ChiniMandi close](https://www.chinimandi.com/sensex-gains-700-points-nifty-above-25300-on-final-trading-day-of-2026/),
  [India TV open](https://www.indiatvnews.com/business/markets/31-december-2026-stock-market-updates-sensex-adds-200-points-nifty-above-25-100-icici-bank-gains-1-66-2026-12-31-1063262).

## 2027-01-01 (Fri, first trading day of 2027)

- **9:30 rule: no trade, move too small.** First 15 min −2 pts (needed about +75 pts, +0.3%, for a CALL). Nifty
  gapped down about 115 pts at the open (25,194.35), then went nowhere for the first 15 minutes, so there was no
  signal either way and no GET READY at 9:22. The 9:30 alert said "no trade today (move too small)". Correct.
- **2 PM expiry rule: no trade, not expiry day.** The afternoon run (started by the morning run at 9:31) logged
  "today is not expiry day (05-Jan-2027)" and stopped. Correct. Next weekly expiry: Tue 5 Jan 2027.
- **Result:** no paper trade today. ₹0.
- **Runs:** cron-job.org started the morning run at 9:05:14 IST. Alerts: "🟢 Bot on · Fri 01 Jan" at 9:14,
  "⏸ 9:30: no trade today (move too small)" at 9:30. Run ended at 9:31, results.csv pushed (commit 7e5464e).
  Afternoon run 9:31-9:31. Both runs succeeded. No errors, no NSE or Yahoo warnings. Nothing broken; no action
  needed. Node.js 20 deprecation warning for actions/checkout@v4 and actions/setup-python@v5 still shows
  (housekeeping only, workflow not changed).
- **Live paper scorecard:** 7 trades in 17 trading days, 3 wins, 4 losses, net −₹1,852. Unchanged. CALL-only
  9:30 rule: 1 trade, 1 loss (−₹1,050). 2 PM rule 1/2 (net −₹352). Far too few trades to judge either rule.
- **Market:** Nifty opened 115 pts lower at 25,194.35 on elevated crude (Brent about $90) and geopolitical worries,
  pared most of the loss and closed at 25,275.50, −34.40 (−0.14%); Sensex about 82,154, −95 (−0.12%). PSU banks
  (−0.8%), metals (−0.7%) and oil & gas weakest; autos (+0.6%, on December sales) and FMCG (+0.5%) up. Rupee about
  93.65/$. Sources do not give the intraday high, low or India VIX.
  Sources: [Public TV English / PTI close](https://english.publictv.in/sensex-nifty-erase-opening-losses-end-flat-on-first-trading-day-of-2027-amid-geopolitical-concerns-elevated-crude/),
  [OMMCOM News / IANS close](https://ommcomnews.com/business-news/sensex-nifty-end-marginally-lower-in-2027s-first-trading-session/).
