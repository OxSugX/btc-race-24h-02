# BUILD-PLAN — BTC Race 24h (btc-race-24h-20261201-1800)

Repo: https://github.com/OxSugX/btc-race-24h-02
Race: entries close 3 Dec 2026 01:00 WIB (2026-12-02T18:00Z); race runs 24h after close.
Dev window (frozen): 2026-12-01T18:00Z → 2026-12-02T18:00Z, 1440 x 1m cbBTC bars.
Gate: dev net PnL > $0 (after fees) to race; race window needs ≥1 filled trade
and max drawdown ≤ 25%, else no prize. Ranking = race-window net PnL only.
Prize: $100 total, 50 paid places (1st $20 … 15th–50th $1). No entry fee.

## Strategy design (FRESH — not the old dip-bounce bot)

Family: **Bollinger mean-reversion with a trend gate + RSI confirmation**.
Idea: BTC 1m bars mean-revert around a short rolling band in quiet regimes but
trend hard in bursts; buying the lower band only when the short trend is not
in a hard down-leg, and exiting on a reversion to the band midline or a
time/stop exit, should harvest the chop while dodging the waterfall legs.

Rules (parameters swept, defaults in brackets):
- Signal: close < lower Bollinger band (SMA_N [20] ± K [2.0] σ) → arm.
- Entry: buy full equity when armed AND RSI_M [14] < RSI_BUY [35] AND
  short trend filter passes: close > SMA_T [60] * (1 - TREND_TOL [1.5%])
  (i.e. do not catch a knife in a steep downtrend).
- Exit (first hit wins):
  - TP: close ≥ band midline (SMA_N) → sell all.
  - SL: close ≤ cost * (1 - SL [1.0%]).
  - Trailing: close ≤ peak * (1 - TRAIL [1.2%]) after entry.
  - Max hold: HOLD_MAX [360] bars.
- Cooldown: COOLDOWN [10] bars after any exit.
- One position only, long only, max_slippage 100 bps, full equity per buy.
- Pure integer math in the bot (BigInt-style scaled ints via Python ints);
  no model calls, no network, no wall clock, deterministic.

## Sweep plan

- Offline sim (`sim.py`, exact harness fill math, replicated from the kit
  protocol) over the dev window — fast, thousands of combos.
- Grid: N ∈ {10, 20, 30, 45}, K ∈ {1.5, 2.0, 2.5}, RSI_BUY ∈ {30, 35, 40},
  TREND_TOL ∈ {1.0%, 1.5%, 2.5%}, SL ∈ {0.7%, 1.0%, 1.5%},
  TRAIL ∈ {0.8%, 1.2%, 2.0%}, HOLD_MAX ∈ {120, 360, 720}.
  ≈ 3,888 combos — prune in two passes (coarse → fine around the plateau).
- Selection: highest dev net PnL with max DD ≤ 5% and ≥ 2 trades, preferring
  the middle of a broad profitable plateau (robustness over peak).
  A strategy that only wins on one razor-thin combo is rejected.
- Baselines for reference: run kit baselines on dev (buy-and-hold,
  ema-cross, rsi-bollinger) via grade-local to know the bar to beat.

## Test loop

1. Sweep in sim.py → pick params.
2. Write `main.py` fresh (Python 3.13 stdlib only, NDJSON bars-replay/v1
   protocol, reads hello/batch/done, answers one reply per batch).
3. `grade-local --driver process` (no Docker on this VM) on the dev window:
   verify valid, ≥1 filled trade, net PnL > $0, max DD ≤ 25%.
4. Re-run twice → deterministic (same orders both runs).
5. One reviser subagent: ONE genuine small edit (e.g. README wording or a
   comment/constant tweak), then re-bundle with both sessions.
6. Bundle: `--no-family --dry-run` first, redacted system prompt,
   `--muse-usage` rows, tarball audit (F4), then kit `check`.
7. Submit ONLY with Mas's explicit approval (entry message valid 10 min).

## Files

- `main.py` — the bot (repo root, entrypoint).
- `README.md` — make.fun badge template + run instructions.
- `LICENSE` — MIT (kit `init` writes it).
- `sweep.py`, `sim.py` — local tooling, kept OUT of the repo
  (only main.py + README + LICENSE ship).
