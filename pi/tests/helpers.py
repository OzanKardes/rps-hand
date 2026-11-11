"""Shared pieces for the tests: scripted audio, a chant builder and a game factory.

Everything runs on a SimClock, so a round takes milliseconds and times are exact.
"""

import random
from collections import deque
from types import SimpleNamespace

from clock import SimClock
from config import Config
from control.decision import make_policy
from control.fake_hand import FakeHand
from control.round_log import RoundLog
from control.state_machine import Game, run
from vision.fake_vision import FakeVision

# How cadence.py reports a chant (measured on the laptop clips):
BEAT_DELAY = 0.09       # a beat is reported ~90 ms after it starts
CONFIRM_DELAY = 0.08    # SHOOT is confirmed ~80 ms after its vowel starts
SH_LEAD = 0.15          # the "sh" of "shoot" starts ~150 ms before its vowel


class ScriptedAudio:
    """Audio events at set times on a SimClock, then ("end", t).

    items: (arrives_at, event) pairs. An event that is an exception instance
    (e.g. KeyboardInterrupt()) is raised at that time instead.
    """

    def __init__(self, clock, items):
        self.clock = clock
        self.items = deque(sorted(items, key=lambda item: item[0]))  # stable: keeps ties in order
        self.ended = False

    def start(self):
        pass

    def stop(self):
        pass

    def get(self, timeout):
        if self.items and self.items[0][0] <= self.clock.now() + timeout:
            at, event = self.items.popleft()
            self.clock.advance_to(at)
            if isinstance(event, BaseException):
                raise event
            return event
        if not self.items and not self.ended:
            self.ended = True
            return ("end", self.clock.now())
        self.clock.sleep(timeout)
        return None


def chant(start=1.0, gap=0.5, fourth="shoot"):
    """One round as cadence.py reports it. Returns (items, pred, confirmed_at).

    Beats at start, start + gap, start + 2 gap; the 4th word lands on time at
    pred = start + 3 gap. fourth: "shoot", "paper" (a wrong word) or None (silence).
    """
    beats = [start + k * gap for k in range(3)]
    pred = start + 3 * gap
    items = [(beats[0] + BEAT_DELAY, ("beat", beats[0], 1, None)),
             (beats[1] + BEAT_DELAY, ("beat", beats[1], 2, beats[1] + 2 * gap)),
             (beats[2] + BEAT_DELAY, ("beat", beats[2], 3, pred))]
    confirmed = pred + CONFIRM_DELAY
    if fourth == "shoot":
        items += [(confirmed, ("beat", pred, 4, pred)),
                  (confirmed, ("shoot", pred - SH_LEAD, confirmed))]
    elif fourth == "paper":
        items += [(confirmed, ("beat", pred, 4, pred)),
                  (confirmed, ("reject", pred, "not sh (0 sh-like, 4 s-like of 6 loud frames)"))]
    return items, pred, confirmed


def make_game(script, audio_items, vision=None, **config_changes):
    """A Game with FakeHand, scripted FakeVision and ScriptedAudio on one SimClock.

    script: FakeVision rows (time_s, label, confidence); config_changes: Config fields.
    """
    config = Config(**{"seed": 1, **config_changes})
    clock = SimClock()
    lines = []
    log = RoundLog(clock, 0.0, out=lines.append)
    hand = FakeHand(config, clock, say=lambda message: log.say("HAND", message))
    if vision is None:
        vision = FakeVision("scripted", script, config, clock, t0=0.0,
                            say=lambda message: log.say("VISION", message))
    game = Game(hand, vision, make_policy(config, random.Random(config.seed)), log, config, clock)
    audio = ScriptedAudio(clock, audio_items)
    return SimpleNamespace(game=game, hand=hand, vision=vision, log=log, clock=clock,
                           audio=audio, lines=lines, config=config)


def play(g):
    """Run the whole main loop (with its safety net) until the audio ends."""
    run(g.game, g.audio, g.hand, g.vision, g.log)


def hand_commands(g):
    """The FakeHand commands in order, without their times."""
    return [command for _, command in g.hand.history]


def first_time(g, command):
    """When the hand was first sent this command (None if never)."""
    return next((t for t, c in g.hand.history if c == command), None)
