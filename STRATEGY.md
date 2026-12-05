# Strategy

This bot trades ETH, SOL and RAY against BTC using 15-minute candles. Each asset has a fast 12-candle exponential moving average (EMA) and a slow 24-candle EMA, both seeded with the first close. It updates them before each decision.

Entries start at step 24. The fast EMA must be more than 0.4% above the slow EMA, and the candle must close above its open. Each buy spends 30% of total holdings, measured in BTC at the latest closes. The bot checks that current exposure is below 50% of total holdings and that BTC remaining after reservations for pending buys covers the new order. This 50% exposure cap is an entry gate on current positions; simultaneous pending buys or price changes can take exposure above it.

Each asset has at most one position. The bot exits the whole position if the fast EMA falls below the slow EMA, the close falls more than 2% below the fill price, or the close falls more than 4% below the highest close since entry (with the fill price as the initial peak). A sell decision starts a 12-candle cooldown for that asset.

There are no entries in the last 24 steps: the final allowed entry decision is step 264. Existing positions continue to follow the exit rules.

Fresh positions ignore the EMA trend-break exit for 4 steps after their buy fills, so one noisy candle cannot whipsaw them out. The 2% stop-loss and 4% trailing stop remain active throughout this minimum hold.

The internal ledger starts with 1 BTC and uses integer pBTC and integer quantities in trillionths of a unit. Orders fill at the next candle's open, including the 0.3% fee and the market's integer rounding. Missing next-step candles reject pending orders. Pending buys reserve their intended spending, and pending orders prevent another decision for the same asset until resolved. Final liquidation belongs to the market: it sells remaining positions at their latest closes with a 0.3% fee; the bot emits no extra decisions at end of input.

The score is final BTC multiplied by one minus the worst drawdown. Protecting capital therefore matters alongside profit. The trend filter, limited sizing, exits, cooldown and late-entry cutoff favor fewer, stronger opportunities. With a 0.3% fee on each trade, avoiding churn also reduces the cost of repeatedly entering and exiting weak trends.
