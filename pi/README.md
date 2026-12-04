# pi/

Everything that runs on the Raspberry Pi 5: vision, audio cadence detection,
the game state machine and servo control, all in Python.

Subfolders:
- `vision/` – capture, the `Vision` interface, fake and real recognisers
- `audio/` – cadence / onset detection, and the audio sources for the game
- `control/` – the game state machine, decision policies, the `Hand` interface,
  fake and real hands, the timing log
- `glove/` – the opponent's flex-sensor glove: ADS1115 driver, fake glove, and
  calibration, shape, confidence and hold time (in the game with `main.py --glove`)
- `tests/` – unit and contract tests (no mic, camera or hand needed)

Files:
- `main.py` – starts vision, the beats (audio or IMU) and the hand and runs the
  game. Each part is picked with a flag (`--vision`, `--hand`, `--beats`,
  `--audio`, `--glove`, `--judge`); see the root README
- `config.py` – every game setting in one place
- `fusion.py` – combines the camera's probabilities with the glove's scores into
  the one reading the decision policy acts on (`--glove`)
- `clock.py` – `Clock` (`time.monotonic()`) and `SimClock`, a pretend clock that
  lets the tests run a whole round in milliseconds
- `requirements.txt` – Python dependencies for the Pi

Run the tests from this folder with the venv active:

    python -m unittest -v
