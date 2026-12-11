"""Portfolio figure: servo-rail current per hand state, from results/current_draw.csv (state,amps).
Writes results/current_draw.png (300 dpi) and .svg.   Usage: python tools/plot_current.py [--stall-est X]"""
import argparse, csv, math, sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')                       # write files only, no window (also works headless)
import matplotlib.pyplot as plt
RESULTS = Path(__file__).resolve().parent.parent / 'results'
TEAL, INK, GREY = '#00897B', '#222222', '#777777'

ap = argparse.ArgumentParser(description='Plot results/current_draw.csv as the portfolio figure.')
ap.add_argument('--stall-est', type=float, metavar='X', help='estimated amps with all 7 servos stalled')
args = ap.parse_args()
# Read the rows in file order. A blank or non-numeric cell stops the script: better no figure than a wrong bar.
src = RESULTS / 'current_draw.csv'
states, amps = [], []
with open(src, newline='', encoding='utf-8-sig') as f:   # utf-8-sig: tolerate the BOM Excel adds
    for line, row in enumerate(csv.DictReader(f), start=2):   # line 1 is the header
        value = (row.get('amps') or '').strip()
        try:
            a = float(value)
            if not math.isfinite(a): raise ValueError           # 'nan' / 'inf' parse but are not readings
        except ValueError:
            sys.exit(f'{src}, line {line}: amps for state {row.get("state")!r} is '
                     + (f'not a number ({value!r})' if value else 'empty'))
        states.append((row.get('state') or '').strip())
        amps.append(a)
if not states: sys.exit(f'{src}: no data rows')

plt.rcParams.update({'font.family': 'sans-serif', 'font.size': 14,   # large enough for an A3 tile
                     'axes.spines.top': False, 'axes.spines.right': False})
fig, ax = plt.subplots(figsize=(8, 5), facecolor='white')

bars = ax.bar(states, amps, width=0.6, color=TEAL)
ax.bar_label(bars, labels=[f'{a:.2f} A' for a in amps], padding=4, color=INK)

# Supply limits: dashed grey lines behind the bars, named at the right-hand end.
for y, name in [(2.0, '2 A board limit'), (3.0, '3 A handbook limit')]:
    ax.axhline(y, color=GREY, ls='--', lw=1.2, zorder=0)
    ax.text(0.995, y + 0.04, name, transform=ax.get_yaxis_transform(), ha='right', va='bottom', fontsize=12, color=GREY)

ax.set_ylim(0, 3.5)
ax.set_ylabel('Servo rail current (A)')
ax.tick_params(axis='x', length=0)          # category axis: labels only, no tick marks

# The stall estimate is off the scale, so show it as an arrow leaving the top of the chart.
if args.stall_est is not None:
    ax.annotate('', xy=(0.02, 1.0), xytext=(0.02, 0.88), xycoords='axes fraction',
                arrowprops=dict(arrowstyle='-|>', color=INK, lw=1.5))
    ax.text(0.04, 0.94, f'All 7 stalled ≈ {args.stall_est:g} A (est. from 1 servo stall test)',
            transform=ax.transAxes, va='center', fontsize=12, color=INK)

ax.annotate('Multimeter in series on servo V+, single readings, meter averages short spikes',
            xy=(0, 0), xycoords='axes fraction', xytext=(0, -30), textcoords='offset points',
            va='top', fontsize=10, color=GREY)

for ext in ('png', 'svg'):
    out = RESULTS / f'current_draw.{ext}'
    fig.savefig(out, dpi=300, bbox_inches='tight', facecolor='white')
    print('wrote', out)
