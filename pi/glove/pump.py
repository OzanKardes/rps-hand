"""Count arm pumps from the IMU, and predict when SHOOT lands.

Feed it every IMU sample (200 Hz) with PumpCounter.update(t_s, ay_g). Each
pump shows as a dip in accel y. The counter works on s = -ay, so a dip is a
peak in s. Hysteresis: s rising above ON_G arms the counter, and s falling back
below OFF_G releases it. The dip's time is the time of the largest s while
armed, so a dip is only reported once it is released (a few tens of ms after
its deepest point).

Rounds: the human pumps three times and throws on the fourth beat. A dip more
than ROUND_GAP_S after the one before starts a new round. Dip 2 must come
BEAT_MIN_S to BEAT_MAX_S after dip 1, and the gap from dip 2 to dip 3 must be
within BEAT_TOLERANCE of the gap from dip 1 to dip 2. If dip 3 misses that but
is still BEAT_MIN_S to BEAT_MAX_S after dip 2, dip 1 was a stray (such as the
arm resetting before a round): dips 2 and 3 become the round's dips 1 and 2.
Otherwise the newest dip starts the round again. The 3rd dip predicts SHOOT
one beat later: shoot_t = t3 + (t3 - t1) / 2. Many people twist the wrist on
SHOOT rather than pumping a fourth time, so the prediction never waits for a
4th dip. If one comes, it is reported as dip 4.

Standard library only. Try it: python tools/pump_eval.py data/imu/imu_pump_normal.csv
"""

from dataclasses import dataclass

ON_G = 1.5             # arm when s = -ay rises above this
OFF_G = 0.9            # release (the dip is over) when s falls below this
REFRACTORY_S = 0.150   # after a dip's deepest point, ignore new dips for this long
ROUND_GAP_S = 1.0      # a dip this long after the one before starts a new round
BEAT_MIN_S = 0.25      # the shortest dip 1 -> dip 2 gap that counts as a beat
BEAT_MAX_S = 0.9       # the longest one
BEAT_TOLERANCE = 0.35  # dip 2 -> dip 3 must be within +-35% of dip 1 -> dip 2
ROUND_DIPS = 4         # three pumps and SHOOT: a dip after the 4th starts a new round


@dataclass(frozen=True)
class PumpEvent:
    kind: str       # "dip", or "predict" for the round's 3rd dip (which is a dip too)
    index: int      # which dip of the round: 1, 2, 3 (always "predict") or 4
    t: float        # the dip's time: its deepest point, in s (the clock passed to update)
    beat_s: float   # the round's beat so far (t3 - t1) / 2 from dip 3 on; None for dip 1
    shoot_t: float  # on "predict": when SHOOT should land; otherwise None


class PumpCounter:
    def __init__(self):
        self.armed = False
        self.peak_s = self.peak_t = None   # the largest s so far while armed, and its time
        self.quiet_until = float("-inf")   # the refractory period ends here
        self.round = []                    # the dip times of the current round

    def update(self, t_s, ay_g):
        """One IMU sample. Returns a PumpEvent when a dip ends, otherwise None."""
        s = -ay_g
        if not self.armed:
            if s > ON_G and t_s >= self.quiet_until:
                self.armed, self.peak_s, self.peak_t = True, s, t_s
            return None
        if s > self.peak_s:
            self.peak_s, self.peak_t = s, t_s
        if s >= OFF_G:
            return None
        self.armed = False
        self.quiet_until = self.peak_t + REFRACTORY_S
        return self._dip(self.peak_t)

    def _dip(self, t):
        """Add a dip at time t to the round (or start a new one) and say what it was."""
        r = self.round
        if not r or t - r[-1] > ROUND_GAP_S or len(r) == ROUND_DIPS:
            fits = False                              # a new round
        elif len(r) == 1:
            fits = BEAT_MIN_S <= t - r[0] <= BEAT_MAX_S
        elif len(r) == 2:
            beat = r[1] - r[0]
            fits = abs((t - r[1]) - beat) <= BEAT_TOLERANCE * beat
            if not fits and BEAT_MIN_S <= t - r[1] <= BEAT_MAX_S:
                del r[0]                              # dip 1 was a stray: dip 2 becomes dip 1
                fits = True
        else:
            fits = True                               # dip 4: SHOOT, when it shows
        if fits:
            r.append(t)
        else:
            r[:] = [t]
        n = len(r)
        if n == 1:
            return PumpEvent("dip", 1, t, None, None)
        if n == 2:
            return PumpEvent("dip", 2, t, r[1] - r[0], None)
        beat = (r[2] - r[0]) / 2
        if n == 3:
            return PumpEvent("predict", 3, t, beat, r[2] + beat)
        return PumpEvent("dip", 4, t, beat, None)
