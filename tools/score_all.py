"""Score pi/audio/cadence.py on the labelled laptop clips, in soft and strict mode.

For each clip it reports real shoots caught, false SHOOTs and false beats (beats
beyond the number of words in each round, plus beats outside any round). The
labels below come from spectrograms and, for 194639, from listening to it.
Only 190512 and 190632 were used to tune the thresholds; the others are for
testing.

Run from the repo root with the venv active (numpy only):
    python tools/score_all.py
    python tools/score_all.py --set MIN_GAP_MS=200          # try a threshold
    python tools/score_all.py --cadence old_cadence.py      # score another version
"""

import argparse
import importlib.util
import sys
import wave
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
CLIPS = REPO / "data" / "laptop_audio" / "p00"

# Per clip: real "shoot" times (start of its "sh", in seconds) and rounds as
# (start, end, number of words). A SHOOT within 0.25 s of a real one is caught.
LABELS = {
    "voice_20261111-190512": dict(
        role="tuning chant",
        shoots=[4.83, 9.77, 14.38, 18.15, 22.18, 26.72],
        rounds=[(3.0, 5.6, 4), (8.0, 10.5, 4), (12.6, 15.0, 4), (16.4, 18.8, 4),
                (20.4, 23.0, 4), (25.0, 27.5, 4)]),
    "voice_20261111-190632": dict(role="typing", shoots=[], rounds=[]),
    # Held-out, as said: shoot, shoot, "paper paper paper", shoot, shoot, shoot,
    # "scissors paper", "paper paper paper", "paper paper paper",
    # "rock scissors shoes paper", "scissors paper", (typing), shoot.
    "voice_20261111-194639": dict(
        role="held-out chant",
        shoots=[4.37, 7.20, 12.60, 15.32, 18.03, 42.56],
        rounds=[(2.4, 5.5, 4), (5.5, 8.6, 4), (8.6, 11.1, 4), (11.1, 13.8, 4), (13.8, 16.5, 4),
                (16.5, 18.9, 4), (18.9, 21.3, 4), (21.3, 24.0, 4), (24.0, 26.4, 4),
                (26.4, 29.8, 4), (29.8, 33.0, 4), (40.8, 44.7, 4)]),
    # Wrong words (labelled from spectrograms, not yet confirmed by listening): rounds ending
    # in "shoot" at the times below; rounds without a "sh" at ~18.4 (3 words), 28.4, 31.0,
    # 33.4 and 35.9 s.
    "voice_20261111-195118": dict(
        role="wrong words",
        shoots=[4.48, 6.78, 9.10, 11.34, 13.35, 15.39, 17.30, 22.34, 24.56, 27.30],
        rounds=[(2.8, 5.3, 4), (5.3, 7.7, 4), (7.7, 10.0, 4), (10.0, 12.2, 4), (12.2, 14.2, 4),
                (14.2, 16.2, 4), (16.2, 18.2, 4), (18.2, 20.8, 3), (20.8, 23.2, 4),
                (23.2, 25.8, 4), (25.8, 28.3, 4), (28.3, 30.8, 4), (30.8, 33.2, 4),
                (33.2, 35.8, 4), (35.8, 39.5, 4)]),
}


def load_cadence(path):
    """Import a cadence.py from path (so an older version can be scored too)."""
    sys.path.insert(0, str(REPO / "pi"))
    spec = importlib.util.spec_from_file_location("cadence_scored", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_wav(path):
    """Read a 16-bit WAV and mix it to mono float."""
    with wave.open(str(path)) as w:
        ch = w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
        return x.reshape(-1, ch).mean(axis=1), w.getframerate()


def run(cadence, audio, sr, strict):
    """Run the detector over a clip; return its events."""
    events = []
    det = cadence.ShootDetector(sr, strict_sh=strict,
                                on_beat=lambda t, n, p: events.append(("beat", t, n)),
                                on_shoot=lambda t, at: events.append(("shoot", t, at)))
    n = det.frame_len
    for i in range(0, len(audio) - n + 1, n):
        det.process(audio[i:i + n], i / sr)
    return events


def score(events, label):
    """Return (real shoots caught, false SHOOT times, false beats) for one clip."""
    shoots = [e[1] for e in events if e[0] == "shoot"]
    real = label["shoots"]
    caught = sum(any(abs(s - r) <= 0.25 for s in shoots) for r in real)
    false_shoots = [s for s in shoots if not any(abs(s - r) <= 0.25 for r in real)]
    beats = [e[1] for e in events if e[0] == "beat"]
    rounds = label["rounds"]
    extra = sum(max(0, sum(a <= b < c for b in beats) - words) for a, c, words in rounds)
    extra += sum(not any(a <= b < c for a, c, _ in rounds) for b in beats)
    return caught, false_shoots, extra


def main():
    """Score every labelled clip in both modes and print a table."""
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cadence", default=str(REPO / "pi" / "audio" / "cadence.py"),
                   help="cadence.py to score (default: the repo's)")
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                   help="override a threshold in cadence.py, e.g. MIN_GAP_MS=200")
    args = p.parse_args()

    cadence = load_cadence(args.cadence)
    for item in args.set:
        name, value = item.split("=", 1)
        setattr(cadence, name, type(getattr(cadence, name))(value))
        print(f"set {name} = {getattr(cadence, name)}")

    print(f"{'clip':26} {'mode':7} {'real shoots caught':>19} {'false SHOOTs':>13} {'false beats':>12}")
    totals = {"soft": [0, 0, 0, 0], "strict": [0, 0, 0, 0]}
    for name, label in LABELS.items():
        path = CLIPS / f"{name}.wav"
        if not path.exists():
            print(f"{name}: missing, skipped")
            continue
        audio, sr = load_wav(path)
        for mode, strict in (("soft", False), ("strict", True)):
            caught, false_shoots, extra = score(run(cadence, audio, sr, strict), label)
            t = totals[mode]
            t[0] += caught
            t[1] += len(label["shoots"])
            t[2] += len(false_shoots)
            t[3] += extra
            where = ", ".join(f"{s:.2f}" for s in false_shoots)
            print(f"{name[-6:] + ' ' + label['role']:26} {mode:7} {caught:>14}/{len(label['shoots']):<4} "
                  f"{len(false_shoots):>13} {extra:>12}   {where}")
    for mode, t in totals.items():
        print(f"{'ALL CLIPS':26} {mode:7} {t[0]:>14}/{t[1]:<4} {t[2]:>13} {t[3]:>12}")


if __name__ == "__main__":
    main()
