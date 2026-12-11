"""Timing figure from game CSVs (glove era): when each event happens relative to the hand's SHOOT (t = 0),
one dot per round, coloured by the human's throw; median marked. Also prints the win rate.
Usage: python plot_timing.py out_basename game_*.csv"""
import csv, sys, random, statistics as st
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COL = {"rock": "#C62828", "paper": "#00897B", "scissors": "#F9A825"}
rows = []
for f in sys.argv[2:]:
    for r in csv.DictReader(open(f)):
        if (r.get("glove_first_read_ms") or "").strip():      # only rounds played with the glove
            rows.append(r)

def ms(r, key):
    try: return float(r[key])
    except (KeyError, ValueError): return None

# Each row of the figure: label and how to get its time (ms, relative to the hand's SHOOT)
events = [
    ("Your SHOOT (IMU, 4th pump)", lambda r: (float(r["sh_s"]) - float(r["predicted_shoot_s"])) * 1000 if r["sh_s"] else None),
    ("Glove first reads throw",    lambda r: ms(r, "glove_first_read_ms")),
    ("Hand commits to counter",    lambda r: ms(r, "decision_ms")),
    ("Fingers start moving",       lambda r: ms(r, "fingers_start_ms")),
    ("Fingers land (est.)",        lambda r: ms(r, "fingers_land_ms")),
]

plt.rcParams.update({"font.family": "sans-serif", "font.size": 9,
                     "axes.spines.top": False, "axes.spines.right": False})
fig, ax = plt.subplots(figsize=(7.5, 3.2))
random.seed(1)
for y, (label, get) in enumerate(events):
    vals = []
    for r in rows:
        v = get(r)
        if v is None: continue
        vals.append(v)
        ax.scatter(v, y + random.uniform(-0.18, 0.18), s=9, color=COL.get(r["gesture"], "#999999"), alpha=0.7, lw=0)
    med = st.median(vals)
    ax.plot([med, med], [y - 0.3, y + 0.3], color="#222222", lw=2)
    ax.text(med, y - 0.36, f"median {med:+.0f} ms", ha="center", va="bottom", fontsize=7.5,
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.9))
ax.axvline(0, color="#222222", lw=1, ls="--")
ax.text(6, -0.75, "hand's SHOOT", fontsize=8, va="bottom")
ax.set_yticks(range(len(events)), [e[0] for e in events]); ax.set_ylim(len(events) - 0.5, -0.9)
ax.set_xlabel("time relative to the hand's SHOOT (ms)"); ax.set_xlim(-600, 400)
ax.tick_params(axis="y", length=0)
for g, c in COL.items():
    ax.scatter([], [], s=20, color=c, label=f"you threw {g}")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=3, frameon=False, fontsize=8)

decided = [r for r in rows if r["outcome"] in ("win", "lose", "draw")]
wins = sum(r["outcome"] == "win" for r in decided)
summary = f"{wins}/{len(decided)} decided rounds won ({100*wins/len(decided):.0f}%) · {len(rows)} glove rounds logged"
ax.set_title(summary, fontsize=9, loc="left")
fig.tight_layout()
for ext in ("png", "svg"):
    fig.savefig(f"{sys.argv[1]}.{ext}", dpi=300, bbox_inches="tight", facecolor="white")
print(summary)
