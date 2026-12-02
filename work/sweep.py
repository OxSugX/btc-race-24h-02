"""Fresh strategy sweep for btc-race-24h-20261201-1800 (dev window 1-2 Dec 2026).

Two NEW families (neither is the old dip-bounce bot):
  A) Bollinger mean-reversion: buy lower-band touch + RSI oversold + trend gate;
     exit at midline / TP / SL / trailing / max-hold.
  B) EMA trend-following: buy on fast>slow EMA cross with price above slow EMA;
     exit on cross-down / TP / SL / trailing / max-hold.
All integer math. One position, long only, full equity, cooldown after exit.
Selection: best net PnL with max DD <= 5% and >= 2 trades, preferring a broad
profitable plateau over a razor-thin peak.
"""
import math
from sim import Sim, load_bars, value

BARS = load_bars('/home/hatch/workspace/makefun-bounty/btc-race-24h-20261201-1800-kit/btc-race-24h-20261201-1800-kit/dataset/bars/CBBTC.ndjson.gz')


def rsi(closes, n):
    """Wilder RSI (integer, scaled x10000) over last n+1 closes; None if short."""
    if len(closes) < n + 1:
        return None
    gains = losses = 0
    for i in range(len(closes) - n, len(closes)):
        d = closes[i] - closes[i - 1]
        if d > 0:
            gains += d
        else:
            losses -= d
    if gains + losses == 0:
        return 5000
    return gains * 10000 // (gains + losses)


def make_bollinger(N=20, K=20000, rsi_n=14, rsi_buy=3500, trend_n=60,
                   trend_tol_bps=150, tp_bps=100, sl_bps=100, trail_bps=120,
                   max_hold=360, cooldown=10):
    closes = []
    held_since = None
    peak_val = 0
    cool_until = -1

    def decide(state):
        nonlocal held_since, peak_val, cool_until
        k = state['seq']
        c = state['close']
        closes.append(c)
        if len(closes) < max(N, trend_n, rsi_n + 1):
            return []
        w = closes[-N:]
        sma = sum(w) // N
        sq = sum(x * x for x in w) // N
        var = sq - sma * sma
        if var <= 0:
            return []
        std = math.isqrt(var)
        lower = sma - std * K // 10000
        if state['qty'] > 0:
            if held_since is None:
                held_since = k
            val = value(state['qty'], c)
            if val > peak_val:
                peak_val = val
            cost = state['cost']
            if (c >= sma
                    or val * 10000 >= cost * (10000 + tp_bps)
                    or val * 10000 <= cost * (10000 - sl_bps)
                    or val * 10000 <= peak_val * (10000 - trail_bps)
                    or (k - held_since) >= max_hold):
                held_since = None
                peak_val = 0
                cool_until = k + cooldown
                return [{'side': 'sell', 'qty': state['qty'], 'bps': 100}]
            return []
        held_since = None
        peak_val = 0
        if k < cool_until:
            return []
        trend = sum(closes[-trend_n:]) // trend_n
        r = rsi(closes, rsi_n)
        if (c <= lower and r is not None and r <= rsi_buy
                and c * 10000 >= trend * (10000 - trend_tol_bps)):
            size = min(state['cash'], state['cash'] + value(state['qty'], c))
            if size >= 1_000_000:
                held_since = k
                peak_val = size
                return [{'side': 'buy', 'notional': size, 'bps': 100}]
        return []
    return decide


def make_ema(fast=12, slow=48, tp_bps=300, sl_bps=100, trail_bps=150,
             max_hold=720, cooldown=5):
    closes = []
    ef = es = None
    held_since = None
    peak_val = 0
    cool_until = -1
    prev_diff = 0

    def decide(state):
        nonlocal ef, es, held_since, peak_val, cool_until, prev_diff
        k = state['seq']
        c = state['close']
        closes.append(c)
        if ef is None:
            ef = es = c
        else:
            ef = (ef * (fast - 1) + c * 2) // (fast + 1)
            es = (es * (slow - 1) + c * 2) // (slow + 1)
        diff = ef - es
        if len(closes) < slow:
            prev_diff = diff
            return []
        if state['qty'] > 0:
            if held_since is None:
                held_since = k
            val = value(state['qty'], c)
            if val > peak_val:
                peak_val = val
            cost = state['cost']
            if (diff <= 0
                    or val * 10000 >= cost * (10000 + tp_bps)
                    or val * 10000 <= cost * (10000 - sl_bps)
                    or val * 10000 <= peak_val * (10000 - trail_bps)
                    or (k - held_since) >= max_hold):
                held_since = None
                peak_val = 0
                cool_until = k + cooldown
                prev_diff = diff
                return [{'side': 'sell', 'qty': state['qty'], 'bps': 100}]
            prev_diff = diff
            return []
        held_since = None
        peak_val = 0
        cross_up = prev_diff <= 0 < diff
        prev_diff = diff
        if k >= cool_until and cross_up and c >= es:
            size = state['cash']
            if size >= 1_000_000:
                held_since = k
                peak_val = size
                return [{'side': 'buy', 'notional': size, 'bps': 100}]
        return []
    return decide


if __name__ == '__main__':
    results = []
    # Family A: Bollinger mean-reversion
    for N in (10, 20, 30, 45):
        for K in (15000, 20000, 25000):
            for rsi_buy in (3000, 3500, 4000):
                for trend_tol in (100, 150, 250):
                    for tp, sl, trail in ((100, 100, 120), (60, 70, 80), (150, 100, 150), (200, 150, 200)):
                        strat = make_bollinger(N=N, K=K, rsi_buy=rsi_buy, trend_tol_bps=trend_tol,
                                               tp_bps=tp, sl_bps=sl, trail_bps=trail)
                        r = Sim(BARS).run(strat)
                        results.append((r['net_pnl_usd'], 'boll', (N, K, rsi_buy, trend_tol, tp, sl, trail),
                                        r['trades'], r['max_dd'], r['fees_usd']))
    results.sort(key=lambda x: -x[0])
    print('=== Bollinger top 15 ===')
    for r in results[:15]:
        print(f"pnl {r[0]:>8.2f} {r[1]} params={r[2]} trades={r[3]} maxdd={r[4]:.3f} fees={r[5]:.2f}")
    print(f"boll profitable: {sum(1 for r in results if r[0] > 0)}/{len(results)}")
    print(f"boll beats buy-hold (+25.26): {sum(1 for r in results if r[0] > 25.26)}")

    # Family B: EMA trend-following
    results_b = []
    for fast, slow in ((8, 32), (12, 48), (12, 96), (24, 96), (8, 48), (24, 144)):
        for tp, sl, trail in ((300, 100, 150), (200, 80, 120), (500, 150, 250), (150, 60, 100), (1000, 200, 300)):
            for max_hold in (360, 720, 1440):
                strat = make_ema(fast=fast, slow=slow, tp_bps=tp, sl_bps=sl,
                                 trail_bps=trail, max_hold=max_hold)
                r = Sim(BARS).run(strat)
                results_b.append((r['net_pnl_usd'], 'ema', (fast, slow, tp, sl, trail, max_hold),
                                  r['trades'], r['max_dd'], r['fees_usd']))
    results_b.sort(key=lambda x: -x[0])
    print('=== EMA top 15 ===')
    for r in results_b[:15]:
        print(f"pnl {r[0]:>8.2f} {r[1]} params={r[2]} trades={r[3]} maxdd={r[4]:.3f} fees={r[5]:.2f}")
    print(f"ema profitable: {sum(1 for r in results_b if r[0] > 0)}/{len(results_b)}")
    print(f"ema beats buy-hold (+25.26): {sum(1 for r in results_b if r[0] > 25.26)}")
