"""RealHand: the servo hand behind the Hand interface (control/hand.py).

Each game command becomes one ServoHand command (servo_hand.py), which sends
pulses to the PCA9685 board. The spec is "Hand interface spec" in
control/README.md. In brief:
  - Every command except start() and safe_stop() starts the motion and returns
    at once. The pump goes from PUMP_TOP to PUMP_BOTTOM and back; its up-stroke
    is sent later by a timer, down_s after the down-stroke (the game passes
    half a beat). Between rounds the elbow rests at PUMP_TOP (READY).
  - The elbow and the fingers are separate commands, timed by the game:
    shoot() is the elbow's full stroke from PUMP_TOP to the shoot end, started
    from the beat timing so it lands at SHOOT whatever the decision; throw(g)
    sets the fingers and wrist together, in one update, once the decision is in.
  - A new command replaces the one in progress, and cancels a pending up-stroke
    (ServoHand's "last command wins" counter).
  - beckon() is the hand's "challenge accepted" (main.py --start duel): palm up,
    the fingers curl and open twice, then READY - timers a newer command cancels.
  - safe_stop() never raises, and returns once the hand is at REST with the PWM cut.

What to tune, and where:
  - pulse widths: control/calibration.json, with tools/servo_jog.py
  - finger and wrist positions of each pose: POSES and WRIST_POSES at the top
    of servo_hand.py
  - the elbow, timings and measured move times: below

Check it, from pi/ (the hand WILL move; without smbus2 or /dev/i2c-1, e.g. on a
laptop, it runs as a dry run that prints the pulses):
    RPS_REAL_HAND=1 python -m unittest tests.test_hand_contract -v
then play with:  python pi/main.py --hand real
"""

import time

from control.hand import GESTURES, Hand
from control.servo_hand import FINGERS, ServoHand, pose_targets

# The elbow, as a fraction of its calibrated travel (0 = open_us, 1 = closed_us): 1.0 is
# the raised end, 0.0 the shoot end, where the throw lands. The pump uses only the part
# between PUMP_TOP and PUMP_BOTTOM (fractions on the same scale; tune them).
ELBOW_DOWN = 1.0     # the raised end (REST)
ELBOW_UP = 0.0       # the shoot end: where the shoot stroke lands
PUMP_TOP = 0.85      # pumps start and end here, and the elbow rests here between rounds
PUMP_BOTTOM = 0.55   # pumps turn here
PUMP_DOWN_S = 0.3    # pump(): down, then back up this long after, unless given down_s
ELBOW_SWING_S = 0.3  # TODO measure on the arm: seconds for the shoot stroke, PUMP_TOP to the end
BECKON_CURL = 0.7    # beckon(): the fingers close this far, then open...
BECKON_STEP_S = 0.3  # ...this long each way, twice (the wrist: calibration.json's palm_up_us)
SETTLE_S = 0.5       # start() / safe_stop(): no position feedback, so wait this long to be still
STAGGER_MS = 0       # space out the servos of each command (spreads current spikes); 0 = off.
#                      Above 0, a shoot stroke during a staggered throw cuts the throw short.
# TODO measure (rule 4 in the README): seconds from throw(g) until the fingers and wrist,
# moving together from the fist, have formed g, with the STAGGER_MS you play with.
MOVE_TIME_S = {"rock": 0.20, "paper": 0.25, "scissors": 0.25}


def _targets(pose, elbow):
    """A whole-hand target, in the order it is sent: elbow, wrist, then the fingers."""
    return {"elbow": elbow, **pose_targets(pose)}


READY = _targets("rock", PUMP_TOP)     # fist, wrist closed, elbow at the top of the pump
REST = _targets("relax", ELBOW_DOWN)   # relaxed, wrist closed, elbow down


class RealHand(Hand):
    """Servo-driven hand. main.py builds it with no arguments; the tests pass a
    ServoHand on a pretend driver, and a shorter settle time."""

    def __init__(self, servos=None, settle_s=SETTLE_S, say=None):
        self.say = say or (lambda message: print(f"[hand] {message}"))
        self.servos = servos  # a ServoHand; made in start() if not given
        self.settle_s = settle_s
        self.started = False

    def start(self):
        if self.servos is None:
            self.servos = ServoHand(stagger_ms=STAGGER_MS, say=self.say)
        self.started = True
        self.say(f"elbow: pumps {PUMP_TOP:g} to {PUMP_BOTTOM:g}, shoot stroke to {ELBOW_UP:g} in "
                 f"ELBOW_SWING_S {ELBOW_SWING_S:g} s (still to be measured on the arm)")
        self.servos.move(REST, "start: REST")
        self._wait_until_still()

    def ready_pose(self):
        self._move(READY, "ready_pose")

    def pump(self, down_s=None):
        self._move(_targets("rock", PUMP_BOTTOM), "pump down")
        # The up-stroke is the second half of this command: a newer command before
        # then (the shoot stroke, safe_stop) cancels it, so it can't pull the elbow back.
        self.servos.after(PUMP_DOWN_S if down_s is None else down_s, {"elbow": PUMP_TOP},
                          "pump up")

    def shoot(self):
        self._move({"elbow": ELBOW_UP}, "shoot stroke")  # the fingers are throw()'s

    def throw(self, gesture):
        if gesture not in GESTURES:
            raise ValueError(f"not a gesture: {gesture!r} (expected one of {GESTURES})")
        self._move(pose_targets(gesture), f"throw {gesture}")  # fingers + wrist, one update

    def beckon(self):
        # palm up, elbow at the top, fingers open; then curl, open, curl, open, READY
        self._move({"wrist": "palm_up", "elbow": PUMP_TOP, **{f: 0.0 for f in FINGERS}},
                   "beckon: palm up")
        for i, curl in enumerate((BECKON_CURL, 0.0, BECKON_CURL, 0.0), 1):
            self.servos.after(i * BECKON_STEP_S, {f: curl for f in FINGERS}, "beckon")
        self.servos.after(5 * BECKON_STEP_S, READY, "beckon: back to READY")

    def reset(self):
        self._move(REST, "reset")

    def safe_stop(self):
        # Blocks on purpose: the README exempts it from the 20 ms rule ("returns only
        # once the hand is still"), and the board keeps pulsing after the program
        # exits, so relax() must have been sent before this returns.
        try:
            if not self.started:
                self.say("safe_stop: not running, nothing to do")
                return
            self.servos.move(REST, "safe_stop: REST")  # also cancels a pending up-stroke
            self._wait_until_still()
            self.servos.relax()
            self.started = False
            self.say("safe_stop: still at REST, PWM off")
        except Exception as e:  # safe_stop must never raise
            self.say(f"safe_stop: error ignored: {e!r}")

    def estimated_move_time_s(self, gesture):
        if gesture not in GESTURES:
            raise ValueError(f"not a gesture: {gesture!r} (expected one of {GESTURES})")
        return float(MOVE_TIME_S[gesture])

    def estimated_shoot_time_s(self):
        return float(ELBOW_SWING_S)

    def estimated_beckon_time_s(self):
        return float(6 * BECKON_STEP_S)  # five steps, then READY's own move

    def _move(self, targets, label):
        if not self.started:
            raise RuntimeError("RealHand: call start() first")
        self.servos.move(targets, label)

    def _wait_until_still(self):
        """Sleep long enough for any move to finish (staggered writes included)."""
        time.sleep(self.settle_s + len(REST) * self.servos.stagger_ms / 1000)
