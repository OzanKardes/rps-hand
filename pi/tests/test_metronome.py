"""The metronome beat source: its event times, a round through the Game, and the
--round-gap-s check. On a SimClock; no hardware needed.

Run from pi/:  python -m unittest tests.test_metronome -v
"""

import contextlib
import io
import sys
import unittest
from unittest import mock

import main
from clock import SimClock
from control.metronome import Metronome
from control.state_machine import RESULT, THROWING
from tests.helpers import make_game


class EventTimes(unittest.TestCase):
    def test_three_rounds_at_120_bpm(self):
        clock = SimClock()
        metro = Metronome(bpm=120, round_gap_s=3.0, clock=clock)
        metro.start()
        got = []
        for _ in range(12):
            event = metro.get(timeout=10)
            self.assertAlmostEqual(clock.now(), event[1])  # given out at its own time
            got.append(event)
        expected = []
        for beat_1 in (0.5, 5.0, 9.5):  # one beat after start, then 3 beats + 3 s gap apart
            shoot_t = beat_1 + 1.5
            expected += [("beat", beat_1, 1, None), ("beat", beat_1 + 0.5, 2, None),
                         ("beat", beat_1 + 1.0, 3, shoot_t), ("shoot", shoot_t, shoot_t)]
        self.assertEqual(len(got), len(expected))
        for g, e in zip(got, expected):
            self.assertEqual(g[0], e[0])
            for a, b in zip(g[1:], e[1:]):
                if b is None:
                    self.assertIsNone(a)
                else:
                    self.assertAlmostEqual(a, b)

    def test_nothing_before_its_time(self):
        clock = SimClock()
        metro = Metronome(clock=clock)
        metro.start()
        self.assertIsNone(metro.get(timeout=0.2))  # beat 1 is at 0.5 s
        self.assertAlmostEqual(clock.now(), 0.2)


class ThroughTheGame(unittest.TestCase):
    def test_one_round(self):
        # beats at 0.5, 1.0, 1.5 s, SHOOT at 2.0 s; the human pumps a fist, then shows paper
        g = make_game([(0.4, "rock", 0.95), (2.03, "paper", 0.9)], [], beat_source="METRO")
        metro = Metronome(clock=g.clock)
        g.hand.start()
        g.game.start()
        g.vision.start()
        metro.start()
        while not g.log.rounds and g.clock.now() < 10:  # run()'s loop, until the round is logged
            event = metro.get(timeout=g.game.wait_s())
            if event is not None:
                g.game.handle(event)
            g.game.tick()
        self.assertIn((THROWING, RESULT), [(old, new) for _, old, new in g.game.transitions])
        self.assertEqual(len(g.log.rounds), 1)
        r = g.log.rounds[0]
        self.assertAlmostEqual(r.pred, 2.0)
        self.assertAlmostEqual(r.confirmed, 2.0)
        self.assertEqual((r.decision.move, r.outcome), ("scissors", "win"))
        self.assertEqual(sum(c == "pump" for _, c in g.hand.history), 3)  # the hand counted


class GapFlag(unittest.TestCase):
    def parse(self, *argv):
        stderr = io.StringIO()
        with mock.patch.object(sys, "argv", ["main.py", *argv]), \
                contextlib.redirect_stderr(stderr):
            try:
                return main.parse_args()
            finally:
                self.stderr = stderr.getvalue()

    def test_defaults(self):
        args = self.parse("--beats", "metronome")
        self.assertEqual((args.bpm, args.round_gap_s), (120, 3.0))
        self.assertIsNone(main.make_imu(args))  # no IMU is opened

    def test_too_short_gap_is_refused(self):
        with self.assertRaises(SystemExit):
            self.parse("--beats", "metronome", "--round-gap-s", "1.0")
        self.assertIn("Use more than 1.5 s", self.stderr)  # result hold + deadline + slowest throw

    def test_metronome_flags_only_with_the_metronome(self):
        with self.assertRaises(SystemExit):
            self.parse("--bpm", "100")


if __name__ == "__main__":
    unittest.main()
