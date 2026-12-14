# Day trading research: what TIIM took from it (December 2026)

Read through the eyes of a professional day trader with ten-plus years of consistent profits. That trader's
first answer is never "add more strategies". It is: protect the account, trade less and better, and only put
money behind an edge that has been measured after costs. The account went from $20,000 to about $6,200
because the core strategies lose a little on every trade (break_retest -0.12R over 1,792 trades,
structure_trend -0.24R over 801). Recovering it starts with stopping that, which the proven-only gate already
does, and with risk rules a professional would recognise.

## 1. Risk first (implemented)

| Rule | Before | Now | Setting |
|---|---|---|---|
| Risk per trade | 1% on the server (5% code default) | unchanged: 1% is professional | `RISK_PER_TRADE` |
| Daily stop | -10% | **-3%**, then no new real trades that day | `DAILY_LOSS_LIMIT` |
| Losing streak | none | **3 real losses in a row: done for the day** | `LOSS_STREAK_PAUSE` (0 = off) |
| Real money only for proven edges | 100 results, positive | unchanged | `PROVEN_MIN_TRADES` |

Blocked setups still trade virtually, so the agents keep learning on a stopped day.

## 2. How the desk thinks (implemented)

The desk's judge and every Learning Center session now work from the same professional lens: capital first,
A+ setups only, size by risk and never by conviction, small fast losses, no trading in chop or in the minutes
around big news, the most liquid hours, the same process every day, every trade reviewed. Markets in order
of priority: indices, commodities (gold, oil) and crypto; stocks and forex only occasionally.

## 3. Four intraday edges from published research (implemented, virtual until proven)

All four are in `tradingbot/strategies/intraday.py`. They start virtual like every new strategy and only
trade real money after 100 results with a positive edge. The published edges are small (a few basis points
per trade after costs), so CFD spreads may eat some of them. That's what the gate is for.

1. **Noise-area breakout** (indices). Zarattini, Aziz & Barbon (2024), "Beat the Market: An Effective
   Intraday Momentum Strategy for S&P500 ETF". Independently replicated on ES and NQ futures, 2010-2024, after
   costs: about 37% winners paid about 2:1, Sharpe about 0.9 (ES) to 1.7 (NQ); it worked better from 2018 on.
   Enter when the close (checked on the hour and half hour) leaves the usual range for that time of day; stop
   back inside the range or past VWAP; flat at 16:00 ET.
2. **Last half-hour momentum** (indices, gold, oil, gas, crypto). Gao, Han, Li & Zhou (2018); Baltussen, Da,
   Lammers & Martens (2021, Journal of Financial Economics), 60+ futures on stocks, bonds, commodities and
   currencies, 1974-2020: the move from yesterday's close to 30 minutes before today's close predicts the last
   30 minutes, because dealers short options and leveraged ETFs must hedge in the direction of the day.
   Larger moves predict more. Crypto uses New York hours (Bitcoin's activity has followed the US close since the
   2024 spot ETFs).
3. **EIA Wednesday oil momentum** (oil). Indriawan, Lien, Wen & Xu (2021): on EIA inventory days, crude's
   reaction to the 10:30 ET report predicts the last half hour before the 14:30 ET settlement. Here the
   reaction is measured from 10:30 to 11:00 ET (our reading of the paper's timing).
4. **Crypto evening hours** (BTC, ETH; long only in uptrends). Quantpedia (2023), 2015-2023: Bitcoin's best
   hours were 21:00-23:00 UTC, stronger in uptrends and high volatility. Newer work (Schmidt & Kraft) says
   Bitcoin's intraday clock moved to New York hours after the spot ETFs, so this is the one most likely to
   have faded.

## 4. Looked at and left out

- **Gold overnight drift** (gold earns its return overnight, loses intraday): holding CFDs overnight costs
  financing and risks gaps. Not worth it on this account.
- **Stocks and forex intraday ideas**: deliberately minor, per the brief. The existing stocks-in-play opening
  range breakout stays; no new forex strategy.
- **Anything without a published, cost-aware test**: social-media setups and "secret" indicators. The Lab can
  still test them, but they get no special treatment.

## 5. What would actually turn the account around

1. Keep real money only on proven strategies (the gate). Most days that means few or no real trades, and that
   is correct while nothing has proven itself.
2. Let the four new strategies and the Lab's best candidates build their 100-result records quickly in
   virtual trading. Several now fire at fixed times every trading day, so the records fill fast.
3. Review weekly: retire strategies that stay negative and keep the losing core ones out of real trading.

Sources read in Chrome on 2026-12-14: SSRN and RePEc listings for Zarattini et al. (2024); Quantitativo,
"Intraday Momentum for ES and NQ" (2025); Baltussen et al. (2021, JFE; Notre Dame author PDF); Wiley/Reading
listings for Shen (2022) "Bitcoin intraday time series momentum"; Quantpedia, "The Seasonality of Bitcoin"
(2023); SSRN listing for Schmidt & Kraft, "Keeping New York's hours"; SSRN listing for Indriawan et al. (2021)
"Intraday Return Predictability in the Crude Oil Market".
