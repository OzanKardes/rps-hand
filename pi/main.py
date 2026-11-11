"""Play rock-paper-scissors: hear the chant, read the throw, move the hand.

Run from the repo root with the venv active:
    python pi/main.py --audio file data/laptop_audio/p00/voice_20261111-190512.wav \\
        --vision-mode scripted                         # replay a recording, scripted human
    python pi/main.py --vision-mode keyboard           # live mic; press r/p/s around SHOOT
    python pi/main.py --vision real --hand real        # on the Pi, once the real parts exist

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
    args = ap.parse_args()
    if args.audio != ["live"] and not (len(args.audio) == 2 and args.audio[0] == "file"):
        ap.error("--audio must be 'live' or 'file PATH'")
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
    csv_path = REPO / config.log_dir / f"game_{datetime.now():%Y%m%d-%H%M%S}.csv"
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
    run(game, audio, hand, vision, log)
    log.out(f"{len(log.rounds)} rounds logged to {csv_path}")


if __name__ == "__main__":
    main()
