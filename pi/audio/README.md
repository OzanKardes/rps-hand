# pi/audio/

Listens for the "rock, paper, scissors, shoot" cadence using the PS3 Eye mic
array (or a USB mic), and reports when "shoot" happens.

Files:
- `trigger.py` – `Trigger` class: finds the PS3 Eye mic by name, detects loud
  onsets against an adaptive noise floor, delivers `time.monotonic()` timestamps
- `cadence.py` – voice trigger for the full "rock, paper, scissors, shoot" chant.
  `ShootDetector` (numpy only) counts the beats and confirms SHOOT by its "sh";
  `Listener` runs it live on the PS3 Eye mic (callback mode, low latency) and
  puts `("beat", t, n, predicted_shoot)`, `("shoot", t, detected_at)` and
  `("reject", t, reason)` on `listener.events`, timed with `time.monotonic()`
  like the camera. `trigger.py` stays as the simple onset detector used by
  `tools/record_pi.py`.

## Test the voice trigger

From the `pi/` folder with the venv active:

    python audio/cadence.py                        # live on the PS3 Eye
    python audio/cadence.py --record --person p01  # live, and save the raw audio
    python audio/cadence.py --file clip.wav        # replay a recording (numpy only)
    python audio/cadence.py --list                 # list input devices

Stay quiet for the first 0.5 s while it measures the noise floor. It prints
each beat, each SHOOT, and why a possible SHOOT was turned down, with the
features to tune against. `--record` asks for consent first, then saves 4-channel
16 kHz WAVs to `data/raw/<person>/voice_<date>.wav` (gitignored); running
`--file` on one reproduces what was printed live. `--recover-missed-beat` also
accepts SHOOT as the 3rd beat when one beat was missed: it is off by default
until the "sh"/"s" split has been checked on recordings. The thresholds are
at the top of `cadence.py`.

## Test the trigger

Needs `libportaudio2` (`sudo apt install libportaudio2`). From the `pi/` folder
with the venv active:

    python audio/trigger.py                      # defaults: --ratio 4 --refractory 1
    python audio/trigger.py --ratio 6 --refractory 0.8

Prints the RMS level, noise floor and threshold twice a second, and
`TRIGGER at <t>` on each detection. Clap or say "shoot" and adjust `--ratio` (higher = less sensitive) and
`--refractory` (seconds ignored after each trigger).
