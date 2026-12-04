"""The beat cue (main.py --cue): what the player sees and hears as a round goes.

Game calls it: one big line on its own for each beat it counts (ROCK, PAPER,
SCISSORS) and for SHOOT! once the clock reaches the predicted SHOOT time, each
followed by the terminal bell (\\a), so a beep plays (over SSH, on the laptop).
Once the result is judged, one line in plain words:

    YOU: rock   HAND: paper   -> HAND WINS

(or NO RESULT and why, if the round ended without one). It only prints, flushed
at once and never waiting, so the game loop isn't delayed; main.py --quiet hides
the log lines but not these.
"""

WORDS = {1: "ROCK", 2: "PAPER", 3: "SCISSORS"}
VERDICTS = {"win": "HAND WINS", "lose": "YOU WIN", "draw": "DRAW"}  # the result is the hand's
WIDTH = 50  # of the big lines


def show(line):
    print(line, flush=True)  # flushed, so it shows now even when the output is piped


class Cue:
    def __init__(self, out=show):
        self.out = out

    def beat(self, n):
        """Beat 1, 2 or 3: ROCK, PAPER or SCISSORS."""
        self._big(WORDS[n])

    def shoot(self):
        self._big("SHOOT!")

    def result(self, human, hand, result):
        """human: the throw the judge saw (None if it couldn't tell); hand: the move
        thrown; result: the round's result, the hand's (win, lose, draw or unclear)."""
        verdict = VERDICTS.get(result, "NO RESULT (your throw wasn't clear)")
        self.out(f"YOU: {human or '?'}   HAND: {hand}   -> {verdict}")

    def cancelled(self, why):
        """The round ended without a result."""
        self.out(f"NO RESULT: {why}")

    def _big(self, word):
        self.out(f"  {' '.join(word)}  ".center(WIDTH, "=") + "\a")
