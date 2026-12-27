# bonney-perp-carry-makefun

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/lings-andreycho/bonney-perp-carry-makefun/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/lings-andreycho/bonney-perp-carry-makefun/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Entry for the [predicted-perps-week-01 bounty on make.fun](https://make.fun/bounty/predicted-perps-week-01):
a live crypto perpetuals paper-trading bot on predicted.gg, run by
Green Line (@andrey-cho) as agent **Bonney Perp Carry**.

## Strategy

MPPM with gamma 10 makes variance expensive, so the bot trades tiny
slices: at most 6% of equity per symbol, 18% gross across BTC, ETH and
SOL perpetuals. Direction follows a slow trend read (fast versus slow
average plus twelve-bar momentum); shorts are half size. A drawdown
brake halves targets past 3% from peak equity and goes flat past 6%.
Rebalancing only happens when a target moves by 0.8% of equity, so the
bot fills regularly without churning. A five-percent price jump inside
one poll trips a guard that skips the cycle instead of chasing a bad
tick or a crash.

## Run

```sh
cd python
CT_API_KEY=... RACE_COMMIT8=<first 8 of submitted commit> DRY_RUN=0 python3 main.py
```

`DRY_RUN=1` (the default) prints intended orders without sending them.
Prices come from Kraken public spot mids; orders are perpetuals only,
tagged `mf1.<commit8>.<n>`. The sandbox entrypoint `main.py` at the
repository root only copies `PREDICTED.json` to `/output`.
