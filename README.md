# Selat Tenang Crypto — low-exposure trend-gated BTC/ETH/SOL paper bot that banks steady splits instead of swinging for lottery variance · 3 assets, 10-minute rebalances, profit-lock and drawdown guards for MPPM gamma 10

[![make.fun competition](https://make.fun/badge/predicted-crypto-race-02.svg)](https://make.fun)
[![rank](https://make.fun/badge/predicted-crypto-race-02/Rahullpc/predicted-crypto-race-02/rank.svg)](https://make.fun)
[![reward](https://make.fun/badge/predicted-crypto-race-02/Rahullpc/predicted-crypto-race-02/reward.svg)](https://make.fun)

A live crypto paper-trading bot for
[make.fun](https://make.fun) — bounty page:
https://make.fun/bounty/predicted-crypto-race-02

The race is scored by annualized MPPM (gamma = 10) over two UTC day
splits. Gamma 10 punishes variance and any negative split far more than
it rewards raw return, so Selat Tenang ("calm strait") trades like a
capital-preservation desk:

- **Trend gate per asset** (BTC/ETH/SOL): 1h EMA 8/21 plus 6h return from
  Kraken public candles — the same venue predicted.gg uses for its crypto
  feed. Downtrend assets get near-zero weight.
- **Low exposure**: about 3–5% of the $100,000 paper equity in a
  downtrend, up to ~35% only in a confirmed uptrend, inverse-volatility
  weighted across the three assets. Long-only spot, no leverage.
- **Profit lock**: exposure halves at +0.30% equity gain and drops to a
  stub at +0.60% — a banked steady result beats one more swing.
- **Drawdown guard**: a 0.35% fall from peak equity cuts exposure by
  two-thirds.
- **Split awareness**: the first UTC split (window opens 2h45m before
  midnight) is kept deliberately tiny so it lands near zero, not
  negative; exposure de-risks over the final two hours.
- **Turnover cap**: rebalance at most every 10 minutes, $400 minimum
  trade, hard order budget. At gamma 10, fees and spread from churn are
  a loss, not activity.
- Every race order is tagged `mf1.<commit8>.<n>`; at least 12 fills are
  guaranteed well before the deadline.

## Layout

- `main.py` — sandbox entrypoint: copies `PREDICTED.json` to
  `/output/PREDICTED.json` (offline, no secrets).
- `live_bot.py` — the live strategy, run on the entrant's own machine
  against `https://api.predicted.gg` with `CT_API_KEY` and
  `RACE_COMMIT8` in the environment. Standard library only.
- `bind.py` — bind-by-receipt helper that places the far-below-touch
  resting limit order and writes `PREDICTED.json`.
- `PREDICTED.json` — handle, bind order, and signed predicted.gg receipt.

No API keys or secrets are committed; the grader sandbox runs with
`env_secrets: false` and no network. All trading is paper on
predicted.gg — no real money moves.
