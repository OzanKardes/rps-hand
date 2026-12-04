"""The beat cue (main.py --cue): what the player sees and hears as a round goes.

Game calls it: one big line on its own for each beat it counts (ROCK, PAPER,
SCISSORS) and for SHOOT! once the clock reaches the predicted SHOOT time, each
followed by the terminal bell (\\a), so a beep plays (over SSH, on the laptop).
Once the result is judged, one line in plain words:

    YOU: rock   HAND: paper   -> HAND WINS

(or NO RESULT and why, if the round ended without one). It only prints, flushed
at once and never waiting, so the game loop isn't delayed; main.py --quiet hides
the log lines but not these. It also remembers them for the camera window
(main.py --show): current() is the big word while it is current, result_line
the last round's result. With out=None it only remembers (--show with --cue off).
"""

from clock import Clock

WORDS = {1: "ROCK", 2: "PAPER", 3: "SCISSORS"}
VERDICTS = {"win": "HAND WINS", "lose": "YOU WIN", "draw": "DRAW"}  # the result is the hand's
WIDTH = 50        # of the big lines
CUE_HOLD_S = 1.0  # current(): a big word is current for at most this long


def show(line):
    print(line, flush=True)  # flushed, so it shows now even when the output is piped


class Cue:
    def __init__(self, out=show, clock=None):
        self.out, self.clock = out, clock or Clock()
        self.word = self.word_t = None  # the last big word, and when it came
        self.result_line = None         # the last round's result line

    def current(self, hold_s=CUE_HOLD_S):
        """The big word while it is current: from its beat until the next cue line
        (the next word, or the round's result), at most hold_s. Otherwise None."""
        if self.word is None or self.clock.now() - self.word_t > hold_s:
            return None
        return self.word

    def beat(self, n):
        """Beat 1, 2 or 3: ROCK, PAPER or SCISSORS."""
        self._big(WORDS[n])

    def shoot(self):
        self._big("SHOOT!")

    def result(self, human, hand, result):
        """human: the throw the judge saw (None if it couldn't tell); hand: the move
        thrown; result: the round's result, the hand's (win, lose, draw or unclear)."""
        verdict = VERDICTS.get(result, "NO RESULT (your throw wasn't clear)")
        self._result(f"YOU: {human or '?'}   HAND: {hand}   -> {verdict}")

    def cancelled(self, why):
        """The round ended without a result."""
        self._result(f"NO RESULT: {why}")

    def _big(self, word):
        self.word, self.word_t = word, self.clock.now()
        self._print(f"  {' '.join(word)}  ".center(WIDTH, "=") + "\a")

    def _result(self, line):
        self.word, self.result_line = None, line
        self._print(line)

    def _print(self, line):
        if self.out is not None:
            self.out(line)
