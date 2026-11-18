"""Play rock-paper-scissors: hear the chant, read the throw, move the hand.

Run from the repo root with the venv active:
    python pi/main.py --audio file data/laptop_audio/p00/voice_20261111-190512.wav \\
        --vision-mode scripted                         # replay a recording, scripted human
    python pi/main.py --vision-mode keyboard           # live mic; press r/p/s around SHOOT
    python pi/main.py --vision real --hand real        # on the Pi, once the real parts exist
    python pi/main.py --vision real --play-test --person p01
        # score the camera: after each round, type what you threw (control/play_test.py)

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
    ap.add_argument("--audio", nargs="+", default=["live"], metavar="SOURCE",
                    help="'live' (PS3 Eye mic, or the default mic) or 'file PATH' "
                         "(replay a 16-bit WAV in real time). Default: live")
    ap.add_argument("--policy", choices=["hold", "fixed"], default=CONFIG.policy,
                    help=f"decision policy (default: {CONFIG.policy})")
    ap.add_argument("--play-test", action="store_true",
                    help="after each round, show the camera's guess, ask what you threw, and "
                         "log it to results/play_test_<date>.csv; totals on Ctrl+C")
    ap.add_argument("--person", help="--play-test: participant ID, e.g. p01")
    args = ap.parse_args()
    if args.audio != ["live"] and not (len(args.audio) == 2 and args.audio[0] == "file"):
        ap.error("--audio must be 'live' or 'file PATH'")
    if args.play_test and not args.person:
        ap.error("--play-test needs --person, e.g. --person p01")
    if args.person and not args.play_test:
        ap.error("--person is only used with --play-test")
    if args.play_test and args.vision == "fake" and args.vision_mode == "keyboard":
        ap.error("--play-test asks you to type your throw, so it can't share the keyboard "
                 "with --vision-mode keyboard")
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


def make_audio(args, clock, say):
    if args.audio == ["live"]:
        from audio.sources import LiveAudio
        return LiveAudio(say)
    from audio.sources import FileAudio
    return FileAudio(args.audio[1], clock)


def main():
    args = parse_args()
    config = dataclasses.replace(CONFIG, policy=args.policy)
    clock = Clock()
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    csv_path = REPO / config.log_dir / f"game_{stamp}.csv"
    log = RoundLog(clock, clock.now(), csv_path)

    hand = make_hand(args, config, clock, lambda message: log.say("HAND", message))
    vision = make_vision(args, config, clock, lambda message: log.say("VISION", message))
    audio = make_audio(args, clock, lambda message: log.say("AUDIO", message))
    policy = make_policy(config, random.Random(config.seed))
    game = Game(hand, vision, policy, log, config, clock)

    # Count time from here: vision and audio start right after this (inside run()),
    # so with --audio file the printed times match the times in the recording.
    log.t0 = clock.now()
    vision_name = args.vision + (f" ({args.vision_mode})" if args.vision == "fake" else "")
    log.say("START", f"vision {vision_name}, hand {args.hand}, audio {' '.join(args.audio)}, "
                     f"policy {config.policy}")
    log.say("START", f"timing log: {csv_path}")
    play_test = None
    if args.play_test:
        from control.play_test import PlayTest
        play_test = PlayTest(args.person, REPO / config.log_dir / f"play_test_{stamp}.csv")
        log.say("START", f"play test for {args.person}: after each round, type what you threw")
    try:
        run(game, audio, hand, vision, log,
            after_round=play_test.after_round if play_test else None)
        log.out(f"{len(log.rounds)} rounds logged to {csv_path}")
    finally:
        if play_test:
            play_test.finish()  # the totals, also after Ctrl+C or an error


if __name__ == "__main__":
    main()
