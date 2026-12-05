"""The PCA9685 driver, ServoHand and RealHand, with no I2C: pretend buses and a
pretend driver that records every pulse. The timer tests run in real time (~2 s).

Run from pi/:  python -m unittest tests.test_servo_hand -v
"""

import sys
import time
import types
import unittest
from unittest import mock

from control.hand import GESTURES
from control.pca9685 import ALL_LED_OFF_H, FULL_OFF, LED0_ON_L, MAX_US, MIN_US, PRE_SCALE, PCA9685
from control.real_hand import (ELBOW_DOWN, ELBOW_SWING_S, ELBOW_UP, MOVE_TIME_S, PUMP_DOWN_S,
                               RealHand)
from control.servo_hand import FINGERS, POSES, SERVOS, ServoHand
from tests.test_hand_contract import HandContract

CAL = {name: {"channel": ch, "open_us": 1000, "closed_us": 2000} for ch, name in enumerate(SERVOS)}
ELBOW = CAL["elbow"]["channel"]
WRIST = CAL["wrist"]["channel"]

# Where the wrist goes in each pose, written out here rather than read from
# servo_hand.py: paper turns it to its open_us, every other pose to its closed_us.
EXPECTED_WRIST = {"open": "closed_us", "rock": "closed_us", "paper": "open_us",
                  "scissors": "closed_us", "relax": "closed_us"}


def quiet(message):
    pass


def pulse(fraction):
    """The pulse CAL gives for a fraction."""
    return round(1000 + 1000 * fraction)


class Recorder:
    """Stands in for the PCA9685: records (time, channel, us); channel None = all off."""

    def __init__(self):
        self.writes = []

    def set_pulse_us(self, channel, us):
        us = round(max(MIN_US, min(MAX_US, us)))
        self.writes.append((time.monotonic(), channel, us))
        return us

    def all_off(self):
        self.writes.append((time.monotonic(), None, None))

    def last(self, channel):
        return [us for _, ch, us in self.writes if ch == channel][-1]


class FakeBus:
    """Stands in for smbus2.SMBus: records register writes. answers=False: no board."""

    def __init__(self, bus=1, answers=True):
        self.answers = answers
        self.writes = []

    def read_byte_data(self, address, register):
        if not self.answers:
            raise OSError(121, "Remote I/O error")
        return 0

    def write_byte_data(self, address, register, value):
        self.writes.append((register, value))

    def write_i2c_block_data(self, address, register, data):
        self.writes.append((register, list(data)))

    def close(self):
        pass


class TestPCA9685(unittest.TestCase):
    def dry(self):
        return PCA9685(dry_run=True, say=quiet)

    def test_register_writes(self):
        pca = self.dry()
        pca.bus, pca.dry_run = FakeBus(), False  # send to the pretend bus instead
        pca.set_frequency(50)
        self.assertIn((PRE_SCALE, 121), pca.bus.writes)
        pca.set_pulse_us(3, 1500)  # 1500 us of a 19988 us period = 307 counts = 0x133
        self.assertEqual(pca.bus.writes[-1], (LED0_ON_L + 4 * 3, [0, 0, 0x33, 0x01]))
        pca.all_off()
        self.assertEqual(pca.bus.writes[-1], (ALL_LED_OFF_H, FULL_OFF))

    def test_pulses_are_clamped(self):
        pca = self.dry()
        self.assertEqual(pca.set_pulse_us(0, MAX_US + 500), MAX_US)
        self.assertEqual(pca.set_pulse_us(0, MIN_US - 100), MIN_US)
        self.assertEqual(pca.set_pulse_us(0, 1234.4), 1234)
        with self.assertRaises(ValueError):
            pca.set_pulse_us(16, 1500)

    def test_dry_run_without_smbus2(self):
        with mock.patch.dict(sys.modules, {"smbus2": None}):  # "import smbus2" fails
            self.assertTrue(PCA9685(say=quiet).dry_run)

    def test_dry_run_without_dev_i2c(self):
        smbus2 = types.SimpleNamespace(SMBus=FakeBus)
        with mock.patch.dict(sys.modules, {"smbus2": smbus2}), \
                mock.patch("os.path.exists", return_value=False):
            self.assertTrue(PCA9685(say=quiet).dry_run)

    def test_no_board_on_a_pi_raises(self):
        smbus2 = types.SimpleNamespace(SMBus=lambda bus: FakeBus(bus, answers=False))
        with mock.patch.dict(sys.modules, {"smbus2": smbus2}), \
                mock.patch("os.path.exists", return_value=True):
            with self.assertRaisesRegex(RuntimeError, r"^PCA9685 not found at 0x40: "
                                                      r"check SDA/SCL/VCC/GND$"):
                PCA9685(say=quiet)
            self.assertTrue(PCA9685(dry_run=True, say=quiet).dry_run)  # unless asked for

    def test_board_found(self):
        smbus2 = types.SimpleNamespace(SMBus=FakeBus)
        with mock.patch.dict(sys.modules, {"smbus2": smbus2}), \
                mock.patch("os.path.exists", return_value=True):
            pca = PCA9685(say=quiet)
        self.assertFalse(pca.dry_run)
        self.assertIn((PRE_SCALE, 121), pca.bus.writes)


class TestServoHand(unittest.TestCase):
    def make(self, stagger_ms=0, cal=CAL):
        self.rec = Recorder()
        return ServoHand(cal, stagger_ms=stagger_ms, say=quiet, driver=self.rec)

    def test_fractions_to_pulses(self):
        hand = self.make()
        for fraction, us in ((0, 1000), (1, 2000), (0.5, 1500), (1.5, 2000), (-1, 1000)):
            hand.set_finger("index", fraction)
            self.assertEqual(self.rec.last(1), us)

    def test_a_servo_mounted_the_other_way_round(self):
        hand = self.make(cal={**CAL, "ring": {"channel": 3, "open_us": 2000, "closed_us": 1000}})
        hand.set_finger("ring", 0.25)
        self.assertEqual(self.rec.last(3), 1750)

    def test_a_pose_in_pulses(self):
        hand = self.make()
        hand.pose("scissors")
        sent = {ch: us for _, ch, us in self.rec.writes}
        self.assertEqual(sent, {0: 2000, 1: 1000, 2: 1000, 3: 2000, 4: 2000, WRIST: 2000})

    def test_each_pose_moves_the_wrist_with_the_fingers(self):
        self.assertEqual(set(EXPECTED_WRIST), set(POSES))  # a new pose needs its wrist above
        # The wrist's own calibration, different from the fingers', must be the one used.
        cal = {**CAL, "wrist": {"channel": WRIST, "open_us": 1200, "closed_us": 1800}}
        for name in POSES:
            with self.subTest(pose=name):
                hand = self.make(cal=cal)
                with mock.patch.object(hand, "move", wraps=hand.move) as move:
                    hand.pose(name)
                move.assert_called_once()  # one command: the wrist and the fingers together
                self.assertEqual(set(move.call_args.args[0]), {"wrist", *FINGERS})
                sent = {ch: us for _, ch, us in self.rec.writes}
                expected = {CAL[f]["channel"]: pulse(POSES[name][f]) for f in FINGERS}
                expected[WRIST] = cal["wrist"][EXPECTED_WRIST[name]]
                self.assertEqual(sent, expected)  # and nothing else (not the elbow)

    def test_bad_names_move_nothing(self):
        hand = self.make()
        for bad in (lambda: hand.pose("lizard"), lambda: hand.set_finger("elbow", 0),
                    lambda: hand.set_servo("knee", 0), lambda: hand.move({"index": 1, "x": 0})):
            with self.assertRaises(ValueError):
                bad()
        self.assertEqual(self.rec.writes, [])
        hand.set_servo("elbow", 1)  # the wrist and the elbow: a position, nothing more
        self.assertEqual(self.rec.last(ELBOW), 2000)

    def test_relax_cuts_the_pwm(self):
        hand = self.make()
        hand.pose("rock")
        hand.relax()
        self.assertEqual(self.rec.writes[-1][1:], (None, None))

    def test_stagger_returns_at_once_and_spaces_the_servos(self):
        hand = self.make(stagger_ms=20)
        start = time.perf_counter()
        hand.pose("rock")
        self.assertLess(time.perf_counter() - start, 0.005)
        time.sleep(0.2)
        times = [t for t, _, _ in self.rec.writes]
        self.assertEqual(len(times), len(FINGERS) + 1)  # and the wrist
        for a, b in zip(times, times[1:]):
            self.assertGreater(b - a, 0.015)

    def test_a_newer_command_cancels_the_rest_of_a_staggered_one(self):
        hand = self.make(stagger_ms=30)
        hand.pose("rock")
        hand.pose("paper")
        time.sleep(0.3)
        for ch in range(len(FINGERS)):
            self.assertEqual(self.rec.last(ch), 1000)  # every finger ends open
        rock = [us for _, _, us in self.rec.writes].count(2000)
        self.assertLessEqual(rock, 1)  # at most the first servo of rock went out

    def test_after_is_dropped_by_a_newer_command(self):
        hand = self.make()
        hand.set_servo("elbow", 1)
        hand.after(0.05, {"elbow": 0})
        hand.set_finger("index", 1)  # a newer command
        time.sleep(0.15)
        self.assertEqual(self.rec.last(ELBOW), 2000)


class TestRealHandPump(unittest.TestCase):
    """The pump's up-stroke is cancelled by any newer command."""

    def setUp(self):
        self.rec = Recorder()
        self.hand = RealHand(ServoHand(CAL, say=quiet, driver=self.rec), settle_s=0.01, say=quiet)
        self.hand.start()
        self.hand.ready_pose()

    def tearDown(self):
        self.hand.safe_stop()

    def elbow_after(self, t):
        return [us for when, ch, us in self.rec.writes if ch == ELBOW and when >= t]

    def test_pump_goes_down_then_up(self):  # so the tests below can see an up-stroke
        t = time.monotonic()
        self.hand.pump()
        time.sleep(PUMP_DOWN_S + 0.1)
        self.assertEqual(self.elbow_after(t), [pulse(ELBOW_DOWN), pulse(ELBOW_UP)])

    def test_pump_then_throw_lands_with_the_elbow_up(self):
        # 4 Dec: the throw lands with the elbow up (was down). The pump's pending
        # up-stroke is cancelled by the throw, so the elbow gets exactly one write.
        self.hand.pump()
        t = time.monotonic()
        self.hand.throw("paper")
        time.sleep(PUMP_DOWN_S + 0.1)
        self.assertEqual(self.elbow_after(t), [pulse(ELBOW_UP)])
        self.assertEqual(self.rec.last(ELBOW), pulse(ELBOW_UP))

    def test_hold_down_stays_down_until_the_throw_lifts_it(self):
        t = time.monotonic()
        self.hand.pump(hold_down=True)  # beat 3
        time.sleep(PUMP_DOWN_S + 0.1)
        self.assertEqual(self.elbow_after(t), [pulse(ELBOW_DOWN)])  # no up-stroke
        self.hand.throw("paper")        # the upward swing
        self.assertEqual(self.elbow_after(t), [pulse(ELBOW_DOWN), pulse(ELBOW_UP)])

    def test_hold_down_then_ready_pose_lifts_it(self):  # the round ended without a throw
        t = time.monotonic()
        self.hand.pump(hold_down=True)
        time.sleep(PUMP_DOWN_S + 0.1)
        self.hand.ready_pose()
        self.assertEqual(self.elbow_after(t), [pulse(ELBOW_DOWN), pulse(ELBOW_UP)])

    def test_a_throw_includes_the_elbows_swing_up(self):
        for g in GESTURES:
            with self.subTest(gesture=g):
                self.assertEqual(self.hand.estimated_move_time_s(g),
                                 max(MOVE_TIME_S[g], ELBOW_SWING_S))

    def test_the_up_stroke_comes_down_s_after_the_down_stroke(self):
        for down_s in (0.1, 0.25):
            with self.subTest(down_s=down_s):
                t = time.monotonic()
                self.hand.pump(down_s=down_s)
                time.sleep(down_s + 0.1)
                down, up = [when for when, ch, _ in self.rec.writes if ch == ELBOW and when >= t]
                self.assertAlmostEqual(up - down, down_s, delta=0.02)

    def test_start_says_the_elbow_swing(self):
        lines = []
        hand = RealHand(ServoHand(CAL, say=quiet, driver=Recorder()), settle_s=0.01,
                        say=lines.append)
        hand.start()
        hand.safe_stop()
        self.assertTrue(lines[0].startswith(f"ELBOW_SWING_S {ELBOW_SWING_S:g} s"), lines[0])

    def test_pump_then_safe_stop_never_lifts_the_elbow(self):
        self.hand.pump()
        t = time.monotonic()
        self.hand.safe_stop()
        time.sleep(PUMP_DOWN_S + 0.1)
        self.assertEqual(self.elbow_after(t), [pulse(ELBOW_DOWN)])
        self.assertEqual(self.rec.writes[-1][1:], (None, None))  # and the last write: PWM off


class TestRealHandThrow(unittest.TestCase):
    """A throw from beat 3's held-down pump: the elbow first, the fingers and wrist late
    enough that both finish together."""

    def setUp(self):
        self.rec = Recorder()
        self.hand = RealHand(ServoHand(CAL, say=quiet, driver=self.rec), settle_s=0.01, say=quiet)
        self.hand.start()

    def tearDown(self):
        self.hand.safe_stop()

    def test_elbow_first_then_both_finish_together(self):
        for g in GESTURES:
            with self.subTest(gesture=g):
                self.hand.pump(hold_down=True)
                t = time.monotonic()
                self.hand.throw(g)
                time.sleep(ELBOW_SWING_S - MOVE_TIME_S[g] + 0.1)
                writes = [(when, ch) for when, ch, _ in self.rec.writes if when >= t]
                self.assertEqual(writes[0][1], ELBOW)  # the elbow's command comes first
                fingers = [when for when, ch in writes[1:]]
                self.assertEqual(len(fingers), len(SERVOS) - 1)  # then the wrist and fingers
                self.assertAlmostEqual(writes[0][0] + ELBOW_SWING_S,  # the elbow arrives...
                                       min(fingers) + MOVE_TIME_S[g],  # ...as the fingers do
                                       delta=0.02)

    def test_a_newer_command_cancels_the_late_fingers(self):
        t = time.monotonic()
        self.hand.throw("paper")  # the wrist would open 50 ms later...
        self.hand.ready_pose()    # ...but this comes first
        time.sleep(ELBOW_SWING_S - MOVE_TIME_S["paper"] + 0.1)
        wrist = [us for when, ch, us in self.rec.writes if ch == WRIST and when >= t]
        self.assertEqual(wrist, [CAL["wrist"]["closed_us"]])  # ready_pose's only


class TestRealHandWrist(unittest.TestCase):
    """The game's commands move the wrist with the fingers and the elbow (a throw: the
    elbow first, then the wrist and fingers)."""

    def setUp(self):
        self.rec = Recorder()
        self.servos = ServoHand(CAL, say=quiet, driver=self.rec)
        self.hand = RealHand(self.servos, settle_s=0.01, say=quiet)
        self.hand.start()

    def tearDown(self):
        self.hand.safe_stop()

    def one_command(self, command, *args):
        """The targets of the single ServoHand command that command(*args) sends."""
        with mock.patch.object(self.servos, "move", wraps=self.servos.move) as move:
            command(*args)
        move.assert_called_once()
        return move.call_args.args[0]

    def test_each_throw_moves_the_wrist(self):
        for gesture in GESTURES:
            with self.subTest(gesture=gesture):
                with mock.patch.object(self.servos, "after", wraps=self.servos.after) as after:
                    first = self.one_command(self.hand.throw, gesture)
                delay, later = after.call_args.args[:2]
                self.assertEqual(list(first), ["elbow"])
                self.assertEqual(set(first) | set(later), set(SERVOS))
                time.sleep(delay + 0.05)
                self.assertEqual(self.rec.last(WRIST), CAL["wrist"][EXPECTED_WRIST[gesture]])

    def test_ready_and_reset_close_the_wrist(self):
        for command in (self.hand.ready_pose, self.hand.reset):
            with self.subTest(command=command.__name__):
                self.hand.throw("paper")  # wrist open
                self.assertEqual(set(self.one_command(command)), set(SERVOS))
                self.assertEqual(self.rec.last(WRIST), CAL["wrist"]["closed_us"])


class TestRealHandOnRecorder(HandContract, unittest.TestCase):
    """The Hand contract, on RealHand with a pretend driver (every run, no hardware)."""

    def make_hand(self):
        return RealHand(ServoHand(CAL, say=quiet, driver=Recorder()), settle_s=0.02, say=quiet)


if __name__ == "__main__":
    unittest.main()
