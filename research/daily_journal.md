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
