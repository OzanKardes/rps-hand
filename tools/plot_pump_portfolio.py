"""Portfolio figure for the IMU pump counter: (left) one round zoomed in, showing the
three pump dips, the beat, and the predicted vs real SHOOT; (right) the prediction
error for every round in the log. Reuses the replay in tools/pump_eval.py.

Run from the repo root:
    python tools/plot_pump_portfolio.py data/imu/imu_pump_normal.csv --round 2
Saves results/pump_portfolio.png (300 dpi) and .svg.
"""
import argparse
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
from pump_eval import load, replay, real_shoot  # noqa: E402  (also puts pi/ on the path)
from glove.pump import ON_G  # noqa: E402

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

TEAL, ORANGE, GREY = "#00897B", "#F57C00", "#666666"

ap = argparse.ArgumentParser()
ap.add_argument("log")
ap.add_argument("--round", type=int, default=2, help="which round to zoom in on (1 = first)")
args = ap.parse_args()

t, ay, gyro = load(args.log)
rounds, _, _ = replay(t, ay)
for rnd in rounds:
    rnd["real"], rnd["ref"] = real_shoot(rnd, t, gyro)
scored = [r for r in rounds if r["ref"] == "4th dip"]   # main number: rounds with a real 4th pump
errors_ms = [(r["shoot_t"] - r["real"]) * 1000 for r in scored]

plt.rcParams.update({"font.family": "sans-serif", "font.size": 9,
                     "axes.spines.top": False, "axes.spines.right": False})
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.5, 2.9), gridspec_kw={"width_ratios": [2.2, 1]})

# Left: one round, time measured from its first dip
rnd = rounds[args.round - 1]
t1 = rnd["dips"][0]
a, b = t1 - 0.4, rnd["real"] + 0.4
idx = [k for k, x in enumerate(t) if a <= x <= b]
ax1.plot([t[k] - t1 for k in idx], [ay[k] for k in idx], color=GREY, lw=1)
ax1.axhline(-ON_G, color="#bbbbbb", lw=0.8, ls="--")
ax1.text(a - t1, -ON_G - 0.05, f" {-ON_G:.1f} g threshold", fontsize=7, color=GREY, ha="left", va="top")
ay_at = dict(zip(t, ay))
for n, d in enumerate(rnd["dips"][:3], 1):
    ax1.plot(d - t1, ay_at[d], "o", color=TEAL, ms=6)
    ax1.annotate(f"pump {n}", (d - t1, ay_at[d]), textcoords="offset points", xytext=(7, -3),
                 ha="left", va="center", fontsize=8, color=TEAL)
ax1.axvline(rnd["shoot_t"] - t1, color=ORANGE, lw=1.5)
ax1.axvline(rnd["real"] - t1, color="#222222", lw=1.2, ls=":")
top = 2.05
ax1.text(rnd["shoot_t"] - t1, top, " predicted\n SHOOT", color=ORANGE, fontsize=8, va="top")
ax1.text(rnd["real"] - t1, top, "real SHOOT \n(4th pump) ", color="#222222", fontsize=8, va="top", ha="right")
d3 = rnd["dips"][2]
ax1.annotate("", xy=(rnd["shoot_t"] - t1, -4.15), xytext=(d3 - t1, -4.15),
             arrowprops=dict(arrowstyle="->", color=ORANGE))
ax1.text(d3 - t1, -4.25, f"+ one beat ({rnd['beat']*1000:.0f} ms)",
         ha="left", va="top", fontsize=7, color=ORANGE)
ax1.set_ylim(-4.75, 2.1)
ax1.set_xlabel("time from first pump (s)"); ax1.set_ylabel("glove accel y (g)")
ax1.set_title("3 pumps set the beat → SHOOT predicted 1 beat later", fontsize=9, loc="left")

# Right: prediction error, every round with a 4th pump
ax2.axhline(0, color="#222222", lw=0.8)
ax2.bar(range(1, len(errors_ms) + 1), errors_ms, color=ORANGE, width=0.7)
ax2.set_xlabel("round"); ax2.set_ylabel("predicted − real SHOOT (ms)")
ax2.set_xticks(range(1, len(errors_ms) + 1, 2))
ax2.set_title(f"error: mean {statistics.mean(errors_ms):+.0f} ms,\nworst {max(errors_ms, key=abs):+.0f} ms ({len(errors_ms)} rounds)",
              fontsize=9, loc="left")

fig.tight_layout()
out = REPO / "results" / "pump_portfolio"
for ext in ("png", "svg"):
    fig.savefig(f"{out}.{ext}", dpi=300, bbox_inches="tight", facecolor="white")
print("saved", out)
