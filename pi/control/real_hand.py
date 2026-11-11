"""RealHand: the servo-driven hand behind the Hand interface.

NOT WRITTEN YET - each method raises NotImplementedError with what to do.
The spec is "Hand interface spec" in control/README.md; the short version is in
control/hand.py. In brief:
  - Poses: READY (fist, wrist neutral, elbow up), REST (open, relaxed, elbow down)
    and the three throws. Put the servo angles for each in POSES below.
  - Every command except start() and safe_stop() starts the motion and returns
    within 20 ms. A two-part motion (pump: down, then up) needs a timer or a
    background thread for its second half.
  - A new command replaces the one in progress.
  - safe_stop() never raises, works from any state, returns once the hand is still.
  - Use time.monotonic() for any timing.

When it's written, check it on the Pi (from pi/; the hand WILL move):
    RPS_REAL_HAND=1 python -m unittest tests.test_hand_contract -v
then play with:  python pi/main.py --hand real
"""

from control.hand import GESTURES, Hand

# TODO: pins / PWM channels, and the servo angles for each pose, e.g.
# PINS = {"thumb": 12, "index": 13, ..., "wrist": 18, "elbow": 19}
# POSES = {"READY": {...}, "REST": {...}, "rock": {...}, "paper": {...}, "scissors": {...}}
# MOVE_TIME_S = {"rock": ..., "paper": ..., "scissors": ...}  # measured, READY -> gesture


class RealHand(Hand):
    """Servo-driven hand. Constructed with no arguments by main.py."""

    def start(self):
        raise NotImplementedError(
            "TODO RealHand.start() in pi/control/real_hand.py: set up the PWM outputs, "
            "power the servos and move to REST. May block until it gets there.")

    def ready_pose(self):
        raise NotImplementedError(
            "TODO RealHand.ready_pose(): set every servo's target to the READY pose "
            "(fist, wrist neutral, elbow up) and return at once.")

    def pump(self):
        raise NotImplementedError(
            "TODO RealHand.pump(): start one elbow stroke down and back up to READY "
            "(finished within one beat, ~0.3 s), and return at once; schedule the up-stroke "
            "with a timer/thread that a later command cancels.")

    def throw(self, gesture):
        if gesture not in GESTURES:
            raise ValueError(f"not a gesture: {gesture!r} (expected one of {GESTURES})")
        raise NotImplementedError(
            "TODO RealHand.throw(gesture): set the elbow to down and the fingers + wrist to "
            "POSES[gesture], cancelling any pump in progress, and return at once.")

    def reset(self):
        raise NotImplementedError(
            "TODO RealHand.reset(): cancel anything in progress and set every servo's "
            "target to REST (open, relaxed, elbow down); return at once.")

    def safe_stop(self):
        raise NotImplementedError(
            "TODO RealHand.safe_stop(): move to REST, wait (time.sleep) until it is still, "
            "then stop the PWM or hold. Must never raise (wrap it in try/except), and must be "
            "safe before start(), mid-move, and when called twice.")

    def estimated_move_time_s(self, gesture):
        if gesture not in GESTURES:
            raise ValueError(f"not a gesture: {gesture!r} (expected one of {GESTURES})")
        raise NotImplementedError(
            "TODO RealHand.estimated_move_time_s(gesture): return MOVE_TIME_S[gesture], "
            "measured from READY to the gesture fully formed (e.g. slow-motion video).")
