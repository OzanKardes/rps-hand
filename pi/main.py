"""Play rock-paper-scissors: hear the chant, read the throw, move the hand.

Run from the repo root with the venv active:
    python pi/main.py --audio file data/laptop_audio/p00/voice_20261111-190512.wav \\
        --vision-mode scripted                         # replay a recording, scripted human
    python pi/main.py --vision-mode keyboard           # live mic; press r/p/s around SHOOT
    python pi/main.py --vision real --hand real        # on the Pi, once the real parts exist
    python pi/main.py --vision real --play-test --person p01
        # score the camera: after each round, type what you threw (control/play_test.py)
    python pi/main.py --vision real --glove live --glove-pid p01
        # decide from the camera and p01's sensor glove together (fusion.py)
    python pi/main.py --beats imu-fake                 # beats from (fake) arm pumps, no mic

Each part is chosen with a flag. The real ones are only imported when their flag
asks for them, so swapping a real part in means writing its file and passing the
flag - never editing this one. Settings are in config.py.
"""

import argparse
import dataclasses
import random
import sys
from datetime import datetime
from pathlib import Path

PI = Path(__file__).resolve().parent
REPO = PI.parent
sys.path.insert(0, str(PI))  # so "control.x", "vision.x" and "audio.x" import from anywhere

from clock import Clock  # noqa: E402
from config import CONFIG  # noqa: E402
from control.decision import make_policy  # noqa: E402
from control.round_log import RoundLog  # noqa: E402
from control.state_machine import Game, run  # noqa: E402

DEMO_SCRIPT = PI / "vision" / "scripts" / "demo_190512.csv"
GLOVE_BUS = 1  # the glove's I2C bus (shared with the PCA9685 for now; see glove/README.md)


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vision", choices=["fake", "real"], default="fake",
                    help="gesture recogniser (default: fake)")
    ap.add_argument("--vision-mode", choices=["random", "keyboard", "scripted"], default="random",
                    help="FakeVision mode (default: random)")
    ap.add_argument("--vision-script", default=str(DEMO_SCRIPT),
                    help="CSV for --vision-mode scripted (default: the demo script that matches "
                         "voice_20261111-190512.wav)")
    ap.add_argument("--hand", choices=["fake", "real"], default="fake",
                    help="robotic hand (default: fake)")
    ap.add_argument("--beats", choices=["audio", "imu", "imu-fake"], default="audio",
                    help="where the beats and SHOOT come from: 'audio' (the chant, see "
                         "--audio), 'imu' (arm pumps on the MPU-6500, glove/imu_beats.py) "
                         "or 'imu-fake' (a fake IMU pumping on y every 0.5 s). Default: audio")
    ap.add_argument("--audio", nargs="+", metavar="SOURCE",
                    help="--beats audio: 'live' (PS3 Eye mic, or the default mic) or "
                         "'file PATH' (replay a 16-bit WAV in real time). Default: live")
    ap.add_argument("--policy", choices=["hold", "fixed"], default=CONFIG.policy,
                    help=f"decision policy (default: {CONFIG.policy})")
    ap.add_argument("--play-test", action="store_true",
                    help="after each round, show the camera's guess, ask what you threw, and "
                         "log it to results/play_test_<date>.csv; totals on Ctrl+C")
    ap.add_argument("--person", help="--play-test: participant ID, e.g. p01")
    ap.add_argument("--glove", choices=["off", "fake", "live"], default="off",
                    help="the opponent's sensor glove, fused with the camera (fusion.py): "
                         "'fake' plays throws by itself, 'live' reads the ADS1115 "
                         "(default: off)")
    ap.add_argument("--glove-pid",
                    help="--glove: whose calibration to use (data/glove_calib/<pid>.json, "
                         "from tools/glove_live.py calibrate). Needed for live; without it "
                         "the fake glove uses its own volts")
    args = ap.parse_args()
    if args.audio is not None and args.beats != "audio":
        ap.error("--audio is only used with --beats audio")
    args.audio = args.audio or ["live"]
    if args.audio != ["live"] and not (len(args.audio) == 2 and args.audio[0] == "file"):
        ap.error("--audio must be 'live' or 'file PATH'")
    if args.play_test and not args.person:
        ap.error("--play-test needs --person, e.g. --person p01")
    if args.person and not args.play_test:
        ap.error("--person is only used with --play-test")
    if args.play_test and args.vision == "fake" and args.vision_mode == "keyboard":
        ap.error("--play-test asks you to type your throw, so it can't share the keyboard "
                 "with --vision-mode keyboard")
    if args.glove == "live" and not args.glove_pid:
        ap.error("--glove live needs --glove-pid, e.g. --glove-pid p01 (calibrate first: "
                 "python tools/glove_live.py calibrate --pid p01)")
    if args.glove_pid and args.glove == "off":
        ap.error("--glove-pid is only used with --glove fake or --glove live")
    return args


def make_hand(args, config, clock, say):
    if args.hand == "real":
        from control.real_hand import RealHand
        return RealHand()
    from control.fake_hand import FakeHand
    return FakeHand(config, clock, say)


def make_vision(args, config, clock, say):
    if args.vision == "real":
        from vision.real_vision import RealVision
        return RealVision()
    from vision.fake_vision import FakeVision, load_script
    script = load_script(args.vision_script) if args.vision_mode == "scripted" else None
    return FakeVision(args.vision_mode, script, config, clock, say=say)


def make_glove(args, config):
    """The glove's background sampler (glove/flex.py), not started yet, or None.
    Stops with a hint if there is no ADS1115 or no calibration for --glove-pid."""
    if args.glove == "off":
        return None
    from glove.flex import FINGERS, Glove, load_calibration, make_calibration
    if args.glove == "live":
        from glove.ads1115 import ADS1115
        source = ADS1115(bus=GLOVE_BUS)
        if source.dry_run:
            sys.exit("--glove live: no ADS1115 to read here (see above). "
                     "For a dry run use --glove fake")
        cal = None  # parse_args() makes sure there is a --glove-pid
    else:
        from glove.fake_glove import FIST_V, OPEN_V, FakeGlove
        source = FakeGlove()
        cal = make_calibration("fake", {f: OPEN_V for f in FINGERS},  # its own volts
                               {f: FIST_V for f in FINGERS}, config)
    if args.glove_pid:
        try:
            cal = load_calibration(args.glove_pid, config=config)
        except (FileNotFoundError, ValueError) as e:
            sys.exit(f"--glove-pid: {e}")
    return Glove(source, cal, config)


def make_imu(args):
    """The IMU for --beats imu or imu-fake (None for --beats audio).
    Stops with a hint if --beats imu finds no MPU-6500."""
    if args.beats == "audio":
        return None
    from glove.mpu6500 import MPU6500, FakeMPU6500
    if args.beats == "imu-fake":
        return FakeMPU6500(pump_axis="y", pump_g=2.5)
    imu = MPU6500(bus=GLOVE_BUS)
    if imu.dry_run:
        sys.exit("--beats imu: no MPU-6500 to read here (see above). "
                 "For a dry run use --beats imu-fake")
    return imu


def make_beats(args, imu, clock, say):
    """The beat source: the IMU's arm pumps, or the audio chant."""
    if imu is not None:
        from glove.imu_beats import ImuBeats
        return ImuBeats(imu, say)
    if args.audio == ["live"]:
        from audio.sources import LiveAudio
        return LiveAudio(say)
    from audio.sources import FileAudio
    return FileAudio(args.audio[1], clock)


def main():
    args = parse_args()
    config = dataclasses.replace(CONFIG, policy=args.policy)
    glove = make_glove(args, config)  # first: it may stop with a hint
    imu = make_imu(args)              # this too
    clock = Clock()
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    csv_path = REPO / config.log_dir / f"game_{stamp}.csv"
    log = RoundLog(clock, clock.now(), csv_path)

    hand = make_hand(args, config, clock, lambda message: log.say("HAND", message))
    vision = make_vision(args, config, clock, lambda message: log.say("VISION", message))
    beat_source = "AUDIO" if imu is None else "IMU"
    beats = make_beats(args, imu, clock, lambda message: log.say(beat_source, message))
    policy = make_policy(config, random.Random(config.seed))
    game = Game(hand, vision, policy, log, config, clock, glove=glove, beat_source=beat_source)

    # Count time from here: vision and the beats start right after this (inside run()),
    # so with --audio file the printed times match the times in the recording.
    log.t0 = clock.now()
    vision_name = args.vision + (f" ({args.vision_mode})" if args.vision == "fake" else "")
    glove_name = args.glove + (f" ({glove.cal.pid})" if glove else "")
    beats_name = args.beats + (f" ({' '.join(args.audio)})" if imu is None else "")
    log.say("START", f"vision {vision_name}, hand {args.hand}, beats {beats_name}, "
                     f"glove {glove_name}, policy {config.policy}")
    log.say("START", f"timing log: {csv_path}")
    play_test = None
    if args.play_test:
        from control.play_test import PlayTest
        play_test = PlayTest(args.person, REPO / config.log_dir / f"play_test_{stamp}.csv",
                             guesser="camera+glove" if glove else "camera")
        log.say("START", f"play test for {args.person}: after each round, type what you threw")
    try:
        run(game, beats, hand, vision, log,
            after_round=play_test.after_round if play_test else None)
        log.out(f"{len(log.rounds)} rounds logged to {csv_path}")
    finally:
        if play_test:
            play_test.finish()  # the totals, also after Ctrl+C or an error


if __name__ == "__main__":
    main()
