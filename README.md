# btc-race-24h-02

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/OxSugX/btc-race-24h-02/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/OxSugX/btc-race-24h-02/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

EMA trend-follower for make.fun's "Race a BTC trading bot live for 24 hours"
bounty. Buys Coinbase Wrapped BTC when the fast EMA (24 bars) crosses above
the slow EMA (144 bars), rides the trend with a 1.20% stop-loss and a 2.00%
trailing stop, and never takes a fixed profit — so a strong rally is held to
the end. Pure Python 3.13 standard library, no model calls, no network, no
wall clock; deterministic.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout (one JSON line per
1-minute bar, one reply per batch). See `main.py` for the full strategy.

---

<sub>Entered on [make.fun](https://make.fun/?ref=oxnina369&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards</sub>
