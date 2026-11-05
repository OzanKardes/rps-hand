# pi/audio/

Listens for the "rock, paper, scissors, shoot" cadence using the PS3 Eye mic
array (or a USB mic), and reports when "shoot" happens.

Files:
- `trigger.py` – `Trigger` class: finds the PS3 Eye mic by name, detects loud
  onsets against an adaptive noise floor, delivers `time.monotonic()` timestamps
- `cadence` (planned) – track the full "rock, paper, scissors, shoot" rhythm

## Test the trigger

Needs `libportaudio2` (`sudo apt install libportaudio2`). From the `pi/` folder
with the venv active:

    python audio/trigger.py                      # defaults: --ratio 4 --refractory 1
    python audio/trigger.py --ratio 6 --refractory 0.8

Prints the RMS level, noise floor and threshold twice a second, and
`TRIGGER at <t>` on each detection. Clap or say "shoot" and adjust `--ratio` (higher = less sensitive) and
`--refractory` (seconds ignored after each trigger).
