"""The hand counts the rounds itself: a metronome as the game's beat source.

Metronome has the same interface as audio/sources.LiveAudio and
glove/imu_beats.ImuBeats (start(), stop(), get(timeout)) and gives the same
event tuples, timed with the game's clock. Each round, one beat apart:
    ("beat", t, 1, None), ("beat", t, 2, None), ("beat", t, 3, shoot_t),
    ("shoot", shoot_t, shoot_t)    at shoot_t, one beat after beat 3
then round_gap_s from SHOOT to the next round's beat 1. The first beat 1 comes
one beat after start().

There is no thread: like FileAudio, get() returns the next event once the clock
reaches its time, so the tests can run it on a SimClock.

Main: python pi/main.py --beats metronome [--bpm 120] [--round-gap-s 3.0]
"""

from clock import Clock


class Metronome:
    def __init__(self, bpm=120, round_gap_s=3.0, clock=None):
        self.beat_s = 60 / bpm
        self.round_s = 3 * self.beat_s + round_gap_s  # from one beat 1 to the next
        self.clock = clock or Clock()
        self.first_beat = None
        self.given = 0  # events given out so far

    def start(self):
        self.first_beat = self.clock.now() + self.beat_s

    def stop(self):
        pass

    def get(self, timeout):
        """The next event once the clock reaches its time, or None if that is more
        than timeout seconds away (after waiting timeout seconds)."""
        t, event = self._next()
        if t > self.clock.now() + timeout:
            self.clock.sleep(timeout)
            return None
        self.clock.sleep(t - self.clock.now())
        self.given += 1
        return event

    def _next(self):
        """(time, event) for the next event: 4 per round, beats 1-3 then SHOOT."""
        round_no, i = divmod(self.given, 4)
        beat_1 = self.first_beat + round_no * self.round_s
        t, shoot_t = beat_1 + i * self.beat_s, beat_1 + 3 * self.beat_s
        if i < 2:
            return t, ("beat", t, i + 1, None)
        if i == 2:
            return t, ("beat", t, 3, shoot_t)
        return t, ("shoot", t, t)
