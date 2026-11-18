"""--play-test: play against the camera, and score it round by round.

After each round, main.py's game loop (state_machine.run) calls
PlayTest.after_round(), which:
  1. prints one clear line: what the camera thought you threw, the counter the
     hand threw, the confidence, and when it decided, in ms from the predicted
     SHOOT (negative = before it); or why it fell back, or why the round was aborted
  2. asks what you really threw (r / p / s, Enter to skip) and prints WIN, LOSS or
     DRAW for the hand
  3. adds a row to results/play_test_<date>.csv (columns in FIELDS)
finish() prints the totals; main.py calls it at the end (Ctrl+C, or the end of a
recording).

The game itself is unchanged: the normal log and results/game_<date>.csv (same
date) are still written, with the full timing of every round.
"""

import csv
import statistics
from pathlib import Path

from control.decision import BEATS

THROWS = {"r": "rock", "p": "paper", "s": "scissors"}
ABORTED = {  # Round.outcome of a round that ended early -> why, in words
    "no_shoot": "no SHOOT heard in time",
    "wrong_word": "the 4th word wasn't 'shoot'",
    "chant_restarted": "the chant started again before SHOOT",
    "interrupted": "stopped before the round was over",
}
FIELDS = ["person", "round", "vision_guess", "confidence", "decided_vs_shoot_ms",
          "hand_move", "real_throw", "correct", "result", "note"]
RULE = "=" * 78


def hand_result(move, throw):
    """The hand's result when it threw `move` against the player's `throw`."""
    if move == throw:
        return "draw"
    return "win" if BEATS[throw] == move else "loss"


class PlayTest:
    """Shows, asks about and logs each round. ask and out are input() and print()
    normally; the tests pass their own."""

    def __init__(self, person, csv_path, ask=input, out=print):
        self.person, self.csv_path = person, Path(csv_path)
        self.ask, self.out = ask, out
        self.rows = []  # every row written, for finish()
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(FIELDS)

    def after_round(self, r):
        """Show the round (a control.round_log.Round), ask what was thrown, log it."""
        d = r.decision
        why_aborted = ABORTED.get(r.outcome)
        guess = "" if d is None or d.fallback else d.reading.label  # "" = no usable guess
        row = {"person": self.person, "round": r.number, "vision_guess": guess,
               "confidence": f"{d.reading.confidence:.2f}" if guess else "",
               "decided_vs_shoot_ms": round((d.t - r.pred) * 1000) if d else "",
               "hand_move": d.move if d else "", "real_throw": "", "correct": "",
               "result": "aborted" if why_aborted else "skipped",
               "note": why_aborted or (f"fallback: {d.fallback}" if d.fallback else "")}
        self.out(RULE)
        self.out(self.line(r, row))
        self.out(RULE)
        if why_aborted:
            self._save(row)
            return
        throw = None
        try:
            throw = self._ask_throw()
        finally:  # also on Ctrl+C at the question, so the round is still logged (as skipped)
            if throw:
                row.update(real_throw=throw, correct="yes" if guess == throw else "no",
                           result=hand_result(d.move, throw))
            self._save(row)
        if throw:
            self.out(f"  -> {row['result'].upper()} for the hand ({d.move} against your "
                     f"{throw}); the camera was {'right' if guess == throw else 'wrong'}")

    def line(self, r, row):
        """The one line that sums up the round."""
        if row["result"] == "aborted":
            return f"ROUND {r.number}  ABORTED: {row['note']}"
        d = r.decision
        if row["vision_guess"]:
            seen, hand = f"camera: {row['vision_guess'].upper()} ({row['confidence']})", ""
        else:
            seen, hand = f"camera: no usable guess ({d.fallback})", " (fallback)"
        return (f"ROUND {r.number}  {seen}  ->  hand: {d.move.upper()}{hand}  |  "
                f"decided {row['decided_vs_shoot_ms']:+d} ms vs SHOOT")

    def finish(self):
        """Print the totals."""
        for line in self.summary():
            self.out(line)

    def summary(self):
        """The totals, as lines of text."""
        played = [row for row in self.rows if row["result"] != "aborted"]
        answered = [row for row in played if row["real_throw"]]
        lines = [RULE, f"PLAY TEST {self.person}   rounds: {len(self.rows)} ({len(played)} played, "
                       f"{len(self.rows) - len(played)} aborted, "
                       f"{len(played) - len(answered)} skipped)"]
        n = len(answered)
        if n:
            right = sum(row["correct"] == "yes" for row in answered)
            fallbacks = sum(not row["vision_guess"] for row in answered)
            results = [row["result"] for row in answered]
            lines.append(f"  camera accuracy   {right}/{n} = {right / n:.0%}"
                         + (f" (its {fallbacks} fallbacks count as wrong)" if fallbacks else ""))
            lines.append(f"  hand win rate     {results.count('win')}/{n} = "
                         f"{results.count('win') / n:.0%} ({results.count('draw')} draws, "
                         f"{results.count('loss')} losses)")
        times = [row["decided_vs_shoot_ms"] for row in played]
        if times:
            lines.append(f"  decided vs SHOOT  median {statistics.median(times):+.0f} ms, "
                         f"worst (latest) {max(times):+d} ms, over {len(times)} rounds")
        lines.append(f"  every round: {self.csv_path}")
        return lines

    # --- Inside -----------------------------------------------------------------------

    def _ask_throw(self):
        """What the player really threw, or None if they pressed Enter."""
        while True:
            answer = self.ask("What did you throw? r/p/s, Enter to skip: ").strip().lower()
            if not answer:
                return None
            for key, throw in THROWS.items():
                if answer in (key, throw):
                    return throw
            self.out("  type r, p or s (or just Enter to skip)")

    def _save(self, row):
        """Add the row to the CSV at once, so a crash loses nothing."""
        self.rows.append(row)
        with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, FIELDS).writerow(row)
