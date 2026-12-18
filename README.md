# Nifty Watcher

A read-only bot that watches Nifty 50 every minute during market hours and messages you on Telegram when a trade setup is forming. It never logs in to Groww or any broker, and it never places orders. You still place the trade in Groww yourself.

## Strategy now: FIRST15 (since 18 Dec 2026)

Chosen after testing about 25,600 rule/exit combinations on 1-minute Nifty data from April 2017 to December 2026
(see `research/RESULTS.md`).

- **9:30 AM:** if Nifty moved at least **0.3%** (about 77 points) in the first 15 minutes, and the 5-min close is on
  the same side of the 20-EMA, buy a 1-strike ITM option in that direction (CE if up, PE if down). Otherwise no trade.
- **Stop-loss ₹750 and target ₹750** on 1 lot (Groww Safe Exit). Exit at **2:45 PM** if neither hits.
- At most one trade a day, no entries after 9:40.
- **⚡ GET READY between 9:22 and 9:29** if Nifty is already 60% of the way to the trigger and the trend agrees,
  with the strike to load in Groww.
- Every BUY shows a **risk rating** from market volatility (🟢 under 12%, 🟡 12-18%, 🔴 18%+), the only
  factor that held up in the backtest. 🔴 HIGH days were about breakeven: consider skipping them.
- Backtest 2017-2026 with these settings: about 2 wins in 3, about +₹470 a month on average after ~₹90 costs,
  worst drop about −₹7,600. Profitable in 62% of months, 72% of 3-month periods, 91% of 12-month periods.
  `F15_TARGET_RUPEES=0` (no target, hold to 2:45) made more on average (about ₹1,140 a month) but swung far more
  (worst drop about −₹21,000, 45% of months profitable).

## 3 PM rule (added 18 Dec 2026)

Late-day momentum, documented by Gao, Han, Li & Zhou (Journal of Financial Economics, 2018) and by Baltussen,
Da, Lammers & Martens (JFE, 2021) across 60+ futures markets.

- **3:00 PM:** if Nifty is at least **0.8%** above or below yesterday's close, buy a 1-strike ITM option that way.
- **Stop-loss ₹500, no target, SELL at 3:15 PM** (Groww auto squares off intraday F&O at 3:20 PM).
- ⚡ GET READY at 2:55 if Nifty is already near the trigger.
- Backtest 2017-2026 (1 lot, ~₹90 costs): about 6 trades a month, 2 in 5 win, about +₹1,140 a month, positive in
  9 of 10 years; in plain Nifty points +5 per trade vs ~2.3 points of cost. Entering at 3:05 instead lost money, so
  act at 3:00. With the 9:30 rule: about +₹1,610 a month, positive in all 10 years, worst drop about −₹12,000.
- GitHub jobs are limited to 6 hours, so the morning run starts a separate afternoon run (`mode=afternoon`) when it
  finishes. `L30=0` switches the 3 PM rule off.

`STRATEGY=ORB` switches back to the old opening-range rules below (+₹500 / −₹500), which lost money in every year of
the same backtest.

## Old strategy (STRATEGY=ORB)

## What you'll get on Telegram

| Time | Message |
|---|---|
| 9:15 | 🟢 Bot is on for today |
| 9:45 | 📊 Opening range set, with the CALL and PUT trigger levels |
| Any time to 11:30 | ⚠️ **GET READY**: Nifty is close to a trigger. Open Groww, keep the order ready, don't buy yet |
| | ✅ **ENTER NOW**: a 5-min candle closed past the trigger. Option, strike, approx premium, stop and target |
| | ⏸ / 🚫 / 🏃 No trade: range too narrow or wide, signals conflict, or the move is too late to chase |
| 1:00 | 📊 Midday range set (if there was no morning trade, or after a morning target) |
| 1:00–2:30 | Same GET READY / ENTER NOW alerts for the afternoon |
| After entry | 🎯 target, 🛑 stop, ❌ setup broken (exit now), ⏰ 2:40 warning and 2:45 hard exit |
| No setup | 🛑 "No trade today" |

**Normally one trade per day.** The only exception: if the morning trade hits its **target**, the bot watches 1:00–2:30 PM for **one** more trade and sends it only if it's rated 🟢 LOW risk (🎁 message). Never after a loss, never a third trade. Second trades are tagged in `results.csv` and get their own scorecard line. Set `SECOND_TRADE=0` to switch this off.

## Morning brief and paper-trade scorecard

- **Market check (about 9:20 AM, built into the bot):** after the first 5-minute candle the bot checks US markets (S&P 500, Nasdaq), Asian markets (Nikkei, Hang Seng, Kospi), Brent crude, yesterday's India VIX change, FII/DII flows (NSE), yesterday's Nifty candle and 3-day trend, today's gap, and the option chain (PCR, OI resistance/support). Each factor is 🟢 bullish, 🔴 bearish or ⚪ neutral:
  - **CALLS ONLY** when the score is +2 or more with at most one 🔴; **PUTS ONLY** for the mirror image.
  - **CALLS OR PUTS** when there's no clear tilt (the chart decides).
  - **SKIP TODAY** on an event day in `events.json` (Budget, RBI policy), a gap of 1% or more, a VIX jump of 8% or more, strong conflict (3+ 🟢 and 3+ 🔴), or an expiry day without a clear direction.
  - Add your own skip days to `events.json`: `{"date": "YYYY-MM-DD", "event": "what", "action": "SKIP"}`.
- **Claude's morning brief (8:50 AM):** a news summary in the Claude app. If it can also write `bias.json`, the bot combines both: they must agree, and a CALL vs PUT disagreement means skip.
- **Paper-trade log:** the bot records every day in `results.csv` (entry and exit premium, outcome, P&L after about ₹50 charges) and sends a 📋 summary with a running scorecard: trades, wins, losses, win rate and net P&L. Target and stop are booked at +₹500 / −₹500, the way Groww Safe Exit would. When NSE premiums aren't available, the result is estimated from the Nifty move and marked as estimated.

## The rules it follows

- **Opening range** = high and low of 9:15–9:45. **Midday range** = high and low of 11:30–1:00.
- **CALL** when a 5-min candle closes at least 5 pts above the range high, Nifty is above its 20-EMA (5-min), and India VIX isn't up more than 3% on the day.
- **PUT** when a 5-min candle closes at least 5 pts below the range low, Nifty is below its 20-EMA, and VIX isn't down more than 3%.
- If the filters disagree, it's **no trade**. If the breakout candle is already more than 35 pts past the range, it **doesn't chase**.
- **Strike:** 1 strike ITM (expiry day always ITM). **Size:** 1 lot (65).
- **Stop** = premium − 7.7 (−₹500). **Target** = premium + 7.7 (+₹500). **Hard exit** 2:45 PM.
- **Exit early** if a 5-min candle closes back inside the range.

You can change every number in `config.env`.

## Free cloud setup from your phone (no laptop needed)

GitHub Actions runs the bot on GitHub's servers every weekday at 9:05 AM IST and stops it by 2:50 PM. It's free in a **public** repository. Your Telegram token goes into GitHub **Secrets**, so it stays hidden even though the code is public.

1. **Telegram:** create the bot with @BotFather and copy the token. Open your bot and tap **Start**. Then open **@userinfobot**, tap Start, and copy your **Id** number (that's your chat id).
2. **GitHub** (in Chrome on your phone, tap ⋮ → tick **Desktop site**): New repository → name `nifty-watcher` → **Public** → tick "Add a README file" → Create.
3. **Add file → Upload files** → upload `nifty_watcher.py` and `requirements.txt` → Commit changes.
4. **Add file → Create new file** → name it `.github/workflows/nifty-watcher.yml` (type the slashes) → paste the contents of that file from this folder → Commit changes.
5. **Settings → Secrets and variables → Actions → New repository secret**, twice:
   - `TELEGRAM_BOT_TOKEN` = your BotFather token
   - `TELEGRAM_CHAT_ID` = your Id number
6. **Actions** tab → **Nifty Watcher** → **Run workflow** → mode `test` → Run. A test message should arrive on Telegram within about a minute.

After that it starts by itself every weekday at 9:05 AM. Notes:
- GitHub sometimes starts scheduled runs 5–30 minutes late. The bot still builds the 9:15–9:45 range from history, so a late start is fine.
- If the repository has no activity for 60 days, GitHub pauses scheduled runs and emails you; one tap on "Enable workflow" turns it back on.
- To watch the market right now (e.g. mid-day), use Run workflow with mode `live`.
- NSE often blocks cloud servers, so premiums may show "check Groww". The alerts still work.

## Setup on a laptop (alternative, about 15 minutes)

### 1. Create your Telegram bot
1. In Telegram, open **@BotFather**, send `/newbot`, and pick a name, e.g. "Meet Nifty Watcher".
2. Copy the **token** it gives you.
3. Open your new bot, tap **Start**, and send it "hi".

### 2. Install
You need Python 3.9 or newer.
```bash
cd nifty_watcher
pip install -r requirements.txt
```
(Windows: use `py -m pip install -r requirements.txt`, and `py` instead of `python` below.)

### 3. Configure
1. Copy `config.env.example` to `config.env`.
2. Paste the token after `TELEGRAM_BOT_TOKEN=`.
3. Run `python nifty_watcher.py --get-chat-id` and paste the number after `TELEGRAM_CHAT_ID=`.

### 4. Test
```bash
python nifty_watcher.py --test
```
You should get a Telegram message showing the Nifty price, VIX, and whether NSE premiums are reachable.

See how it would have alerted on a past day (Yahoo keeps about 60 days of 5-min data):
```bash
python nifty_watcher.py --replay 2026-12-07
```
Add `--send` to receive the replay alerts on Telegram too.

### 5. Run it every trading day
```bash
python nifty_watcher.py
```
Leave it running. It wakes at 9:14 AM IST on weekdays, stops at 3:00 PM, and waits for the next day by itself. Your computer must stay on and awake:

- **Mac:** `caffeinate -i python3 nifty_watcher.py` stops the Mac sleeping while it runs.
- **Windows:** Settings → System → Power → set "Sleep" to Never while plugged in.
- **Server (most reliable):** a small Linux VPS. Copy the folder there and create `/etc/systemd/system/nifty-watcher.service`:
  ```ini
  [Unit]
  Description=Nifty Watcher
  After=network-online.target

  [Service]
  WorkingDirectory=/home/YOURUSER/nifty_watcher
  ExecStart=/usr/bin/python3 /home/YOURUSER/nifty_watcher/nifty_watcher.py
  Restart=always

  [Install]
  WantedBy=multi-user.target
  ```
  Then run `sudo systemctl enable --now nifty-watcher`. If it restarts mid-day, it remembers today's alerts (the `state/` folder) and won't send a second entry.

## Limits

- **Data delay:** Yahoo's free data can lag about a minute. Always confirm the price in Groww before buying.
- **Premiums:** read from NSE's public option chain when NSE allows it. NSE sometimes blocks scripts; then the alerts say "check Groww", and target/stop alerts are estimated from the Nifty move.
- **Holidays:** if there's no data by 9:40 it tells you, and stops for the day at 10:15.
- **Expiry dates:** taken from NSE when reachable, otherwise the next Tuesday (holiday shifts aren't handled in that fallback).
- **No guarantee:** these are mechanical rules, not a prediction. Many breakouts fail; that's what the stop is for. Watch it for **3–5 days without trading** (paper trade) before you put money on its alerts.

Logs are written to `nifty_watcher.log`.
