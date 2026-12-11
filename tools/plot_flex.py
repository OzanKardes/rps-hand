"""Flex-sensor figure: (left) index + ring voltage over time, shaded by the shape the glove detected;
(right) every sample as index_v vs ring_v, showing rock / paper / scissors form separate clusters.
Usage: python plot_flex.py glove_session.csv out_basename [t_start t_end]"""
import csv, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COL = {"rock": "#C62828", "paper": "#00897B", "scissors": "#F9A825"}   # shape colours
SHADE = dict(COL, fault="#9E9E9E")                                       # fault = sensor flagged, ignored
src, out = sys.argv[1], sys.argv[2]
t_a, t_b = (float(sys.argv[3]), float(sys.argv[4])) if len(sys.argv) > 4 else (3.0, 20.0)

rows = list(csv.DictReader(open(src)))
t0 = int(rows[0]["t_ns"])
t = [(int(r["t_ns"]) - t0) / 1e9 for r in rows]
iv = [float(r["index_v"]) for r in rows]
rv = [float(r["ring_v"]) for r in rows]
shape = [r["shape"] for r in rows]

plt.rcParams.update({"font.family": "sans-serif", "font.size": 9,
                     "axes.spines.top": False, "axes.spines.right": False})
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.5, 2.9), gridspec_kw={"width_ratios": [2.2, 1]})

# Left: time series in the chosen window, background coloured by detected shape
w = [k for k, x in enumerate(t) if t_a <= x <= t_b]
start = w[0]
for k in w[1:] + [None]:                       # walk runs of the same shape
    if k is None or shape[k] != shape[start]:
        end = (k if k is not None else w[-1])
        if shape[start] in SHADE:
            ax1.axvspan(t[start] - t_a, t[end] - t_a, color=SHADE[shape[start]], alpha=0.15 if shape[start] in COL else 0.35, lw=0)
            if t[end] - t[start] > 1.0:
                ax1.text((t[start] + t[end]) / 2 - t_a, 1.95, shape[start], ha="center", fontsize=8, color=COL[shape[start]])
        start = k if k is not None else start
ax1.plot([t[k] - t_a for k in w], [iv[k] for k in w], color="#222222", lw=1.2, label="index")
ax1.plot([t[k] - t_a for k in w], [rv[k] for k in w], color="#777777", lw=1.2, ls="--", label="ring")
ax1.set_xlim(0, t_b - t_a); ax1.set_ylim(0, 2.1)
ax1.set_xlabel("time (s)"); ax1.set_ylabel("divider voltage (V)")
ax1.plot([], [], color=SHADE["fault"], alpha=0.5, lw=6, label="fault (ignored)")
ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3, frameon=False, fontsize=8)
ax1.set_title("Straight finger = high voltage, bent = low", fontsize=9, loc="left")

# Right: all samples of the session, one dot each, coloured by detected shape
for s, c in COL.items():
    xs = [iv[k] for k in range(len(rows)) if shape[k] == s]
    ys = [rv[k] for k in range(len(rows)) if shape[k] == s]
    ax2.scatter(xs, ys, s=2, color=c, alpha=0.35, lw=0, label=f"{s} ({len(xs)})", rasterized=True)
ax2.set_xlabel("index (V)"); ax2.set_ylabel("ring (V)")
ax2.set_xlim(0.2, 1.9); ax2.set_ylim(0.2, 1.9)
ax2.legend(loc="upper left", frameon=False, fontsize=7, markerscale=4, handletextpad=0.2)
ax2.set_title("2 sensors → 3 separate clusters", fontsize=9, loc="left")

fig.tight_layout()
for ext in ("png", "svg"):
    fig.savefig(f"{out}.{ext}", dpi=300, bbox_inches="tight", facecolor="white")
print("ok")
