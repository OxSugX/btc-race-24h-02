"""Out-of-sample robustness check for finalists: dev halves + old race dev window."""
from sim import Sim, load_bars
from sweep import make_ema
from sweep2 import make_donchian, make_ema_exit

NEW = load_bars('/home/hatch/workspace/makefun-bounty/btc-race-24h-20261201-1800-kit/btc-race-24h-20261201-1800-kit/dataset/bars/CBBTC.ndjson.gz')
OLD = load_bars('/home/hatch/workspace/makefun-bounty/btc-race-24h-20261130-0200-kit/btc-race-24h-20261130-0200-kit/dataset/bars/CBBTC.ndjson.gz')


def bah(state):
    if state['seq'] == 0:
        return [{'side': 'buy', 'notional': state['cash'], 'bps': 10000}]
    return []


FINALISTS = [
    ('emaX hold-long (None,150,250,1440,False)', lambda: make_ema_exit(tp_bps=None, sl_bps=150, trail_bps=250, max_hold=1440, exit_cross=False)),
    ('emaX hold-long mh720 (None,150,250,720,False)', lambda: make_ema_exit(tp_bps=None, sl_bps=150, trail_bps=250, max_hold=720, exit_cross=False)),
    ('emaX TP400 (400,150,250,1440,False)', lambda: make_ema_exit(tp_bps=400, sl_bps=150, trail_bps=250, max_hold=1440, exit_cross=False)),
    ('ema classic TP200 (24,144,200,80,120,360)', lambda: make_ema(fast=24, slow=144, tp_bps=200, sl_bps=80, trail_bps=120, max_hold=360)),
    ('donchian (120,60,100,200)', lambda: make_donchian(N=120, M=60, sl_bps=100, trail_bps=200)),
    ('buy-and-hold', lambda: bah),
]

WINDOWS = [('dev full', NEW), ('dev 1st half', NEW[:720]), ('dev 2nd half', NEW[720:]), ('old dev (28-29 Nov)', OLD)]

print(f"{'strategy':<42} " + ' '.join(f"{w[0]:>20}" for w in WINDOWS))
for name, mk in FINALISTS:
    cells = []
    for wname, bars in WINDOWS:
        r = Sim(bars).run(mk())
        cells.append(f"${r['net_pnl_usd']:>7.2f} ({r['trades']:>2}t,dd{r['max_dd']:.2f})")
    print(f"{name:<42} " + ' '.join(f"{c:>20}" for c in cells))
