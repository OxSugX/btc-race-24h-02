"""Sweep round 2 for btc-race-24h-20261201-1800 — trend families only.

  C) Donchian breakout: buy on close > highest high of last N bars;
     sell on close < lowest low of last M bars, or SL/trailing.
  D) Pullback-in-uptrend: uptrend = EMA48 > EMA144; buy when price pulls
     back to the fast EMA (within eps) or RSI(14) dips below rsi_buy;
     sell on EMA cross-down / trailing / SL / max-hold.
  E) EMA(24,144) exit variants: cross-down only, trailing-only, no TP.
Plus a half-window robustness check for the finalists.
"""
import math
from sim import Sim, load_bars, value

BARS = load_bars('/home/hatch/workspace/makefun-bounty/btc-race-24h-20261201-1800-kit/btc-race-24h-20261201-1800-kit/dataset/bars/CBBTC.ndjson.gz')
HALF = BARS[:720], BARS[720:]


def rsi(closes, n):
    if len(closes) < n + 1:
        return None
    gains = losses = 0
    for i in range(len(closes) - n, len(closes)):
        d = closes[i] - closes[i - 1]
        if d > 0:
            gains += d
        else:
            losses -= d
    return 5000 if gains + losses == 0 else gains * 10000 // (gains + losses)


def make_donchian(N=40, M=20, sl_bps=100, trail_bps=200, max_hold=1440, cooldown=5):
    closes, highs, lows = [], [], []
    held_since = None
    peak_val = 0
    cool_until = -1

    def decide(state):
        nonlocal held_since, peak_val, cool_until
        k = state['seq']
        bar = state['bars'][k]
        c, h, l = bar['c'], bar['h'], bar['l']
        closes.append(c)
        highs.append(h)
        lows.append(l)
        if len(closes) < max(N, M) + 1:
            return []
        if state['qty'] > 0:
            if held_since is None:
                held_since = k
            val = value(state['qty'], c)
            if val > peak_val:
                peak_val = val
            cost = state['cost']
            if (c <= min(lows[-M - 1:-1])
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
        if k >= cool_until and c > max(highs[-N - 1:-1]):
            if state['cash'] >= 1_000_000:
                held_since = k
                peak_val = state['cash']
                return [{'side': 'buy', 'notional': state['cash'], 'bps': 100}]
        return []
    return decide


def make_pullback(fast=12, mid=48, slow=144, eps_bps=20, rsi_buy=4500,
                  sl_bps=100, trail_bps=150, max_hold=720, cooldown=5):
    closes = []
    ef = em = es = None
    held_since = None
    peak_val = 0
    cool_until = -1

    def decide(state):
        nonlocal ef, em, es, held_since, peak_val, cool_until
        k = state['seq']
        c = state['close']
        closes.append(c)
        if ef is None:
            ef = em = es = c
        else:
            ef = (ef * (fast - 1) + c * 2) // (fast + 1)
            em = (em * (mid - 1) + c * 2) // (mid + 1)
            es = (es * (slow - 1) + c * 2) // (slow + 1)
        if len(closes) < slow:
            return []
        uptrend = em > es and c >= es
        if state['qty'] > 0:
            if held_since is None:
                held_since = k
            val = value(state['qty'], c)
            if val > peak_val:
                peak_val = val
            cost = state['cost']
            if (ef <= es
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
        if k < cool_until or not uptrend:
            return []
        near_ema = c * 10000 <= ef * (10000 + eps_bps)
        r = rsi(closes, 14)
        if near_ema or (r is not None and r <= rsi_buy):
            if state['cash'] >= 1_000_000:
                held_since = k
                peak_val = state['cash']
                return [{'side': 'buy', 'notional': state['cash'], 'bps': 100}]
        return []
    return decide


def make_ema_exit(fast=24, slow=144, tp_bps=None, sl_bps=100, trail_bps=150,
                  max_hold=1440, cooldown=5, exit_cross=True):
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
            hit = (val * 10000 <= cost * (10000 - sl_bps)
                   or val * 10000 <= peak_val * (10000 - trail_bps)
                   or (k - held_since) >= max_hold)
            if tp_bps is not None:
                hit = hit or val * 10000 >= cost * (10000 + tp_bps)
            if exit_cross:
                hit = hit or diff <= 0
            if hit:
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
            if state['cash'] >= 1_000_000:
                held_since = k
                peak_val = state['cash']
                return [{'side': 'buy', 'notional': state['cash'], 'bps': 100}]
        return []
    return decide


if __name__ == '__main__':
    res = []
    for N, M in ((20, 10), (40, 20), (60, 30), (30, 15), (120, 60)):
        for sl, trail in ((100, 200), (70, 120), (150, 300), (200, 400)):
            r = Sim(BARS).run(make_donchian(N=N, M=M, sl_bps=sl, trail_bps=trail))
            res.append((r['net_pnl_usd'], 'donch', (N, M, sl, trail), r['trades'], r['max_dd'], r['fees_usd']))
    res.sort(key=lambda x: -x[0])
    print('=== Donchian top 10 ===')
    for r in res[:10]:
        print(f"pnl {r[0]:>8.2f} {r[1]} params={r[2]} trades={r[3]} maxdd={r[4]:.3f} fees={r[5]:.2f}")
    print(f"donch profitable: {sum(1 for r in res if r[0] > 0)}/{len(res)}")

    res = []
    for eps in (0, 20, 50):
        for rsi_buy in (4000, 4500, 5000):
            for sl, trail in ((80, 120), (100, 150), (150, 250)):
                for mh in (360, 720, 1440):
                    r = Sim(BARS).run(make_pullback(eps_bps=eps, rsi_buy=rsi_buy, sl_bps=sl, trail_bps=trail, max_hold=mh))
                    res.append((r['net_pnl_usd'], 'pull', (eps, rsi_buy, sl, trail, mh), r['trades'], r['max_dd'], r['fees_usd']))
    res.sort(key=lambda x: -x[0])
    print('=== Pullback top 10 ===')
    for r in res[:10]:
        print(f"pnl {r[0]:>8.2f} {r[1]} params={r[2]} trades={r[3]} maxdd={r[4]:.3f} fees={r[5]:.2f}")
    print(f"pull profitable: {sum(1 for r in res if r[0] > 0)}/{len(res)}")

    res = []
    for tp in (None, 200, 400):
        for sl, trail in ((80, 120), (100, 150), (150, 250), (200, 300)):
            for mh in (720, 1440):
                for xc in (True, False):
                    r = Sim(BARS).run(make_ema_exit(tp_bps=tp, sl_bps=sl, trail_bps=trail, max_hold=mh, exit_cross=xc))
                    res.append((r['net_pnl_usd'], 'emaX', (tp, sl, trail, mh, xc), r['trades'], r['max_dd'], r['fees_usd']))
    res.sort(key=lambda x: -x[0])
    print('=== EMA-exit top 10 ===')
    for r in res[:10]:
        print(f"pnl {r[0]:>8.2f} {r[1]} params={r[2]} trades={r[3]} maxdd={r[4]:.3f} fees={r[5]:.2f}")
    print(f"emaX profitable: {sum(1 for r in res if r[0] > 0)}/{len(res)}")
