"""RealHand: the servo hand behind the Hand interface (control/hand.py).

Each game command becomes one ServoHand command (servo_hand.py), which sends
pulses to the PCA9685 board. The spec is "Hand interface spec" in
control/README.md. In brief:
  - Every command except start() and safe_stop() starts the motion and returns
    at once. The pump's up-stroke is sent later by a timer, down_s after the
    down-stroke (the game passes half a beat) - except on beat 3:
    pump(hold_down=True) leaves the elbow down, and the throw (elbow up) is the
    upward swing.
  - A throw starts the elbow first and the fingers and wrist late enough that
    both finish together: ELBOW_SWING_S - MOVE_TIME_S[g] later, by a timer.
  - A new command replaces the one in progress, and cancels a pending up-stroke
    (ServoHand's "last command wins" counter).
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
from control.servo_hand import ServoHand, pose_targets

# The elbow, as a fraction of its calibrated travel (0 = open_us, 1 = closed_us).
ELBOW_UP = 0.0
ELBOW_DOWN = 1.0
PUMP_DOWN_S = 0.3    # pump(): elbow down, then back up this long after, unless given down_s
ELBOW_SWING_S = 0.3  # TODO measure on the arm: seconds for the elbow to swing from down to up
SETTLE_S = 0.5       # start() / safe_stop(): no position feedback, so wait this long to be still
STAGGER_MS = 0       # space out the servos of each command (spreads current spikes); 0 = off
# TODO measure (rule 4 in the README): seconds from throw(g) until the fingers and wrist
# have formed g, e.g. from slow-motion video, with the STAGGER_MS you play with.
MOVE_TIME_S = {"rock": 0.20, "paper": 0.25, "scissors": 0.25}
# A throw starts from beat 3's pump, held down: the elbow swings up, and the fingers
# start late enough to form g as it arrives (or with it, if they are slower), so it
# has landed once both are done (estimated_move_time_s).
THROW_TIME_S = {g: max(s, ELBOW_SWING_S) for g, s in MOVE_TIME_S.items()}


def _targets(pose, elbow):
    """A whole-hand target, in the order it is sent: elbow, wrist, then the fingers."""
    return {"elbow": elbow, **pose_targets(pose)}


READY = _targets("rock", ELBOW_UP)     # fist, wrist closed, elbow up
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
        self.say(f"ELBOW_SWING_S {ELBOW_SWING_S:g} s (still to be measured on the arm): throws "
                 + ", ".join(f"{g} {s:g} s" for g, s in THROW_TIME_S.items()))
        self.servos.move(REST, "start: REST")
        self._wait_until_still()

    def ready_pose(self):
        self._move(READY, "ready_pose")

    def pump(self, hold_down=False, down_s=None):
        self._move(_targets("rock", ELBOW_DOWN), "pump down, held" if hold_down else "pump down")
        if hold_down:
            return  # beat 3: the next command lifts the elbow (the throw, or ready_pose)
        # The up-stroke is the second half of this command: a newer command before
        # then (a throw, safe_stop) cancels it, so the elbow can't jump back up.
        self.servos.after(PUMP_DOWN_S if down_s is None else down_s, {"elbow": ELBOW_UP},
                          "pump up")

    def throw(self, gesture):
        if gesture not in GESTURES:
            raise ValueError(f"not a gesture: {gesture!r} (expected one of {GESTURES})")
        # The elbow swings up first (4 Dec: throws end with the elbow up); the fingers and
        # wrist start late enough to finish with it. Like the pump's up-stroke, that second
        # half is dropped if a newer command comes in first.
        delay = max(0.0, ELBOW_SWING_S - MOVE_TIME_S[gesture])
        if delay == 0:
            self._move(_targets(gesture, ELBOW_UP), f"throw {gesture}")
            return
        self._move({"elbow": ELBOW_UP}, f"throw {gesture}: elbow")
        self.servos.after(delay, pose_targets(gesture), f"throw {gesture}: fingers")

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
        return float(THROW_TIME_S[gesture])

    def _move(self, targets, label):
        if not self.started:
            raise RuntimeError("RealHand: call start() first")
        self.servos.move(targets, label)

    def _wait_until_still(self):
        """Sleep long enough for any move to finish (staggered writes included)."""
        time.sleep(self.settle_s + len(REST) * self.servos.stagger_ms / 1000)
