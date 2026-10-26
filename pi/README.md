# pi/

Everything that runs on the Raspberry Pi 5: vision, audio cadence detection,
the game state machine and servo control, all in Python.

Subfolders:
- `vision/` – capture, preprocessing, inference
- `audio/` – cadence / onset detection
- `control/` – state machine, servo driver

Planned files:
- `main` – starts vision, audio and control and ties them together
- `requirements.txt` – Python dependencies for the Pi
