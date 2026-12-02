"""Offline replay simulator for agent-fun/bars-replay/v1 (BTC race dev window).

Replicates the harness fill math exactly (contracts/bars-protocol.ts header +
sim/bars/engine.ts): every division truncates toward zero (BigInt `/`).

Buy (a = spend in raw USDC units = micro-USDC):
  spend = notional * 9996 // 10000
  price = open * 10002 * y * (y + a) // (10000 * D * D)   [M = y(y+a)/D^2]
  qty   = spend * 10**13 // (price * 10**6)
  cash -= notional; y += a
Sell (a = value(qty, open)):
  price = max(1, open * 9998 * y*y // (10000 * (D*D + a*y)))
  gross = qty * price * 10**6 // 10**13
  proceeds = gross * 9996 // 10000
  cash += proceeds; y = D*D*y // (D*D + a*y)
Flatten at end: sell at last close vs last bar c_depth, no slippage cap.
max_slippage: buy price*10000 > close*(10000+bps) -> reject;
              sell price*10000 < close*(10000-bps) -> reject.
value(qty, price) = qty * price * 10**6 // 10**13
"""
import gzip, json

FEE_BPS = 4
SLIP_BPS = 2
MIN_NOTIONAL = 1_000_000
MAX_WEIGHT_BPS = 10_000
MAX_ORDERS_PER_BAR = 16
START_CASH = 1_000_000_000
PRICE_SCALE = 5
QTY_SCALE = 8
QUOTE_SCALE = 6
VAL_DEN = 10 ** (QTY_SCALE + PRICE_SCALE)  # 10**13
VAL_NUM = 10 ** QUOTE_SCALE               # 10**6


def value(qty, price):
    return qty * price * VAL_NUM // VAL_DEN


def load_bars(path):
    bars = []
    with gzip.open(path, 'rt') as f:
        for line in f:
            b = json.loads(line)
            bars.append({
                't': int(b['t']), 'o': int(b['o']), 'h': int(b['h']),
                'l': int(b['l']), 'c': int(b['c']),
                'o_depth': [int(x) for x in b['o_depth']],
                'c_depth': [int(x) for x in b['c_depth']],
            })
    return bars


class Sim:
    def __init__(self, bars):
        self.bars = bars
        self.cash = START_CASH
        self.qty = 0
        self.cost = 0
        self.trades = 0
        self.fees = 0
        self.peak_equity = START_CASH
        self.max_dd = 0.0
        self.equity_curve = []

    def equity(self, close):
        return self.cash + value(self.qty, close)

    def _mark(self, close):
        eq = self.equity(close)
        self.equity_curve.append(eq)
        if eq > self.peak_equity:
            self.peak_equity = eq
        dd = (self.peak_equity - eq) / self.peak_equity if self.peak_equity else 0.0
        if dd > self.max_dd:
            self.max_dd = dd

    def run(self, decide):
        """decide(state) -> list of orders, where state has .cash .qty .cost .close .depth_c .seq .bars_seen.
        Orders: {'side':'buy','notional':int,'bps':int} or {'side':'sell','qty':int,'bps':int}.
        Returns dict with net_pnl, trades, fees, max_dd, final cash."""
        bars = self.bars
        n = len(bars)
        pending = []  # orders decided on batch k, to resolve at bar k+1 open
        for k in range(n):
            bar = bars[k]
            close = bar['c']
            self._mark(close)
            # report fills of pending orders at this bar's open
            if pending:
                self._resolve(pending, bar, prev_close=pending_close)
                pending = []
            if k == n - 1:
                break
            state = {
                'seq': k, 'cash': self.cash, 'qty': self.qty, 'cost': self.cost,
                'close': close, 'depth_c': bar['c_depth'][0],
                'bars': bars, 'k': k,
            }
            orders = decide(state) or []
            # decision-time validation
            accepted = []
            cash_left = self.cash
            for o in orders[:MAX_ORDERS_PER_BAR]:
                if o['side'] == 'buy':
                    notional = o['notional']
                    if self.qty > 0:
                        continue  # max_open_positions
                    if notional < MIN_NOTIONAL:
                        continue
                    if notional > cash_left:
                        continue  # insufficient_cash
                    # max weight: position value at close after buy <= equity
                    if value(self.qty, close) + notional > self.equity(close):
                        continue
                    cash_left -= notional
                    accepted.append(o)
                else:
                    q = o['qty']
                    if q <= 0 or q > self.qty:
                        continue
                    if q < self.qty and value(q, close) < MIN_NOTIONAL:
                        continue
                    accepted.append(o)
            pending = accepted
            pending_close = close
        # flatten at last close vs last bar c_depth
        if self.qty > 0:
            bar = bars[-1]
            D = bar['c_depth'][0]
            self._sell(self.qty, bar['c'], D, slippage_cap=None)
        final_cash = self.cash
        self._mark(bars[-1]['c'])
        return {
            'net_pnl_usd': (final_cash - START_CASH) / 1e6,
            'trades': self.trades,
            'fees_usd': self.fees / 1e6,
            'max_dd': self.max_dd,
            'final_cash_usd': final_cash / 1e6,
        }

    def _resolve(self, orders, bar, prev_close):
        D = bar['o_depth'][0]
        y = D
        open_px = bar['o']
        for o in orders:
            if o['side'] == 'buy':
                notional = o['notional']
                spend = notional * (10000 - FEE_BPS) // 10000
                a = spend
                price = open_px * (10000 + SLIP_BPS) * y * (y + a) // (10000 * D * D)
                if price * 10000 > prev_close * (10000 + o['bps']):
                    continue  # max_slippage
                q = spend * 10 ** 13 // (price * 10 ** 6)
                if q == 0:
                    continue  # zero_amount
                self.cash -= notional
                self.fees += notional - spend
                self.qty += q
                self.cost += spend
                self.trades += 1
                y += a
            else:
                q = o['qty']
                a = value(q, open_px)
                price = max(1, open_px * (10000 - SLIP_BPS) * y * y // (10000 * (D * D + a * y)))
                if price * 10000 < prev_close * (10000 - o['bps']):
                    continue  # max_slippage
                gross = value(q, price)
                proceeds = gross * (10000 - FEE_BPS) // 10000
                self.cash += proceeds
                self.fees += gross - proceeds
                if self.qty > 0:
                    self.cost = self.cost * (self.qty - q) // self.qty
                self.qty -= q
                self.trades += 1
                y = D * D * y // (D * D + a * y)

    def _sell(self, q, price_ref, D, slippage_cap):
        # flatten: sell at price_ref (last close) vs depth D
        a = value(q, price_ref)
        y = D
        price = max(1, price_ref * (10000 - SLIP_BPS) * y * y // (10000 * (D * D + a * y)))
        gross = value(q, price)
        proceeds = gross * (10000 - FEE_BPS) // 10000
        self.cash += proceeds
        self.fees += gross - proceeds
        self.qty = 0
        self.cost = 0


if __name__ == '__main__':
    bars = load_bars('/home/hatch/workspace/makefun-bounty/btc-race-24h-20261201-1800-kit/btc-race-24h-20261201-1800-kit/dataset/bars/CBBTC.ndjson.gz')
    print('bars:', len(bars))

    # buy-and-hold: full cash on batch 0, bps 10000
    def bah(state):
        if state['seq'] == 0:
            return [{'side': 'buy', 'notional': state['cash'], 'bps': 10000}]
        return []
    print('buy-and-hold:', Sim(bars).run(bah), '(grade-local: -2.768185, 1 trade)')

    # momentum: buy full cash on batch 24
    def mom(state):
        if state['seq'] == 24:
            return [{'side': 'buy', 'notional': state['cash'], 'bps': 10000}]
        return []
    print('momentum:', Sim(bars).run(mom), '(grade-local: -3.262095, 1 trade)')


def ema_cross_test():
    """Port of baselines/ema-cross/main.ts (EMA8/21 cross, ROI +50%, stop -20%)."""
    bars = load_bars('/home/hatch/workspace/makefun-bounty/btc-race-24h-20261201-1800-kit/btc-race-24h-20261201-1800-kit/dataset/bars/CBBTC.ndjson.gz')
    fast_warm, slow_warm = [], []
    fast = slow = None
    gap = now = None
    down = False

    def decide(state):
        nonlocal fast, slow, gap, now, down
        c = state['close']
        # step fast EMA8
        if fast is not None:
            fast += (2 / 9) * (c - fast)
        else:
            fast_warm.append(c)
            if len(fast_warm) == 8:
                fast = sum(fast_warm) / 8
        if slow is not None:
            slow += (2 / 22) * (c - slow)
        else:
            slow_warm.append(c)
            if len(slow_warm) == 21:
                slow = sum(slow_warm) / 21
        gap = now
        now = (fast - slow) if (fast is not None and slow is not None) else None
        if now is None or now >= 0:
            down = False
        orders = []
        if gap is None or now is None:
            return []
        if now < 0 and gap >= 0:
            down = True
        held_qty = state['qty']
        if held_qty > 0:
            val = value(held_qty, c)
            cost = state['cost']
            if down or val * 2 >= cost * 3 or val * 5 <= cost * 4:
                orders.append({'side': 'sell', 'qty': held_qty, 'bps': 100})
        else:
            if now > 0 and gap <= 0:
                eq = state['cash'] + value(held_qty, c)
                stake = eq  # slots=1
                by_weight = 10000 * eq // 10000
                sl = min(stake, by_weight, state['cash'])
                if sl >= 1_000_000:
                    orders.append({'side': 'buy', 'notional': sl, 'bps': 100})
        return orders
    print('ema-cross:', Sim(bars).run(decide), '(grade-local: -86.30124, 58 trades, dd 0.090881735)')
