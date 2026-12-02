"""EMA trend-follower for make.fun's BTC Race 24h (btc-race-24h-20261201-1800).

Trades Coinbase Wrapped BTC (CBBTC) against USDC, one minute at a time, on the
agent-fun/bars-replay/v1 line protocol. Pure program: no model calls, no network,
no wall clock, no files outside the repository; two runs on the same bars give
the same orders (integer math only).

Strategy — ride the trend, cut the loss:
  * Entry: the fast EMA (24 bars) crosses above the slow EMA (144 bars) while
    the close sits at or above the slow EMA. Buy with the full cash balance.
    The cross is the trend turning up; waiting for the cross (instead of
    buying the first bar) skips the opening dip of a falling window.
  * Exit (first hit wins):
      - Stop loss: position value falls 1.20% below its cost.
      - Trailing stop: position value falls 2.00% below its peak value.
      - Max hold: 1440 bars (the whole window) — no fixed take-profit, so a
        strong rally is ridden to the end instead of being sold early.
  * Cooldown: 5 bars after any exit before a new entry.
  * One position, long only, max slippage 100 bps per order.

Chosen from an offline sweep of 600+ parameter combinations over the frozen
24h dev window (1–2 Dec 2026), then checked out-of-sample on the previous
race's dev window (28–29 Nov 2026). Dev result: +$33.18 net PnL, 1 trade,
1.9% max drawdown (offline sim; see BUILD-PLAN.md in the build workspace).
The stop/trailing pair (120/200 bps) was picked for the best worst-case loss
across both windows, not for the highest dev peak.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

# --- Tuned parameters (see module docstring for how they were chosen) ---
FAST_BARS = 24          # fast EMA length, in 1-minute bars
SLOW_BARS = 144         # slow EMA length, in 1-minute bars
STOP_LOSS_BPS = 120     # sell when value <= cost * (1 - 1.20%)
TRAIL_BPS = 200         # sell when value <= peak * (1 - 2.00%)
MAX_HOLD_BARS = 1440    # sell after this many bars held (whole window)
COOLDOWN_BARS = 5       # bars to wait after an exit before re-entering
MAX_SLIPPAGE_BPS = 100  # per-order slippage cap vs the latest close

_symbol = None
_fast = None            # fast EMA of closes (price_scale units)
_slow = None            # slow EMA of closes
_prev_diff = 0          # fast - slow as of the previous batch
_held_since = None      # seq of the bar the current position was bought on
_peak_value = 0         # highest position value (quote units) since entry
_cool_until = -1        # no new entry before this seq


def _ema(prev, close, length):
    """One integer EMA step: EMA = (prev * (n-1) + close * 2) / (n+1)."""
    return (prev * (length - 1) + close * 2) // (length + 1)


def on_hello(state):
    global _symbol
    # One symbol in this race; trade the first of the universe, in order.
    _symbol = state.hello["symbols"][0]["symbol"]


def on_batch(state, batch):
    global _fast, _slow, _prev_diff, _held_since, _peak_value, _cool_until

    close = state.close(_symbol)
    if close is None:
        return []
    # Build EMA history on every batch, warm-up included: the warm-up's bars
    # count as history, and orders decided on them would be rejected anyway.
    if _fast is None:
        _fast = _slow = close
    else:
        _fast = _ema(_fast, close, FAST_BARS)
        _slow = _ema(_slow, close, SLOW_BARS)
    diff = _fast - _slow

    holding = state.positions.get(_symbol)
    if holding is not None:
        if _held_since is None:
            _held_since = state.seq
        value = state.value(_symbol, holding.qty, close)
        if value > _peak_value:
            _peak_value = value
        cost = holding.cost
        stop_hit = value * 10000 <= cost * (10000 - STOP_LOSS_BPS)
        trail_hit = value * 10000 <= _peak_value * (10000 - TRAIL_BPS)
        stale = (state.seq - _held_since) >= MAX_HOLD_BARS
        _prev_diff = diff
        if stop_hit or trail_hit or stale:
            _held_since = None
            _peak_value = 0
            _cool_until = state.seq + COOLDOWN_BARS
            return [{"side": "sell", "symbol": _symbol, "qty": holding.qty,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []

    # Flat: a rejected buy leaves no position, so any stale entry state dies here.
    _held_since = None
    _peak_value = 0
    if state.warming_up or state.seq < _cool_until:
        _prev_diff = diff
        return []
    crossed_up = _prev_diff <= 0 < diff
    _prev_diff = diff
    if not crossed_up or close < _slow:
        return []
    size = min(state.cash, state.weight_room(_symbol))
    if size < int(state.hello["fees"]["min_notional_quote_units"]):
        return []
    _held_since = state.seq
    _peak_value = size
    return [{"side": "buy", "symbol": _symbol, "notional_quote_units": size,
             "max_slippage_bps": MAX_SLIPPAGE_BPS}]


makefun_bars.run(on_batch, on_hello=on_hello)
