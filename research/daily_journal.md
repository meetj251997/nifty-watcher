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
