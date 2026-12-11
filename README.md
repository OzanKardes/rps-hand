# RPS-Zero (rps-hand)

A robotic hand that plays rock-paper-scissors and always wins. The opponent wears a
sensor glove; the hand reads their throw as it forms and throws the counter.
Imperial College London, Dyson School of Design Engineering, DESE50004 Physical
Computing (Gizmo), Group 21: Ozan Kardes (software, electronics) and Xavier Goff
(mechanism, CAD).

**Demo build:** tag `demo-v3` (merged into `master`). Earlier known-good builds:
`demo-v1`, `demo-v2`, and `demo-fallback`.

## Final build

Everything runs in Python on a Raspberry Pi 5.

```
 Sensor glove (worn by the player)                 Robot hand
 ┌──────────────────────────────┐   I2C bus 2    ┌───────────────────────────────┐
 │ 2 flex sensors (index, ring) │───────────────▶│ Raspberry Pi 5                │
 │   → ADS1115 ADC (0x48)       │                │  pi/glove/   shape + pump beat│
 │ MPU-6500 IMU (0x68)          │                │  pi/fusion.py  decision       │
 └──────────────────────────────┘                │  pi/main.py    game loop      │
                                                 │  pi/control/   hand moves     │
                                                 │  pi/display/   OLED screens   │
                                                 └──────────────┬────────────────┘
                                                      I2C bus 1 │
                                   ┌────────────────────────────┴───────┐
                                   ▼                                    ▼
                        PCA9685 PWM board (0x40)            SSD1306 OLED (0x3C)
                        → 7 servos: 5 fingers, wrist, elbow
```

- **Reading the throw:** the flex sensors tell rock, paper and scissors apart
  (index bent + ring straight is "unknown" and never acted on). Paper and scissors
  are read about 200 ms before SHOOT; rock only at SHOOT, so the hand commits to
  rock early and may correct once.
- **Timing:** the IMU counts the player's arm pumps; three pumps set the beat and
  SHOOT is predicted one beat after the third (`pi/glove/pump.py`).
- **Power:** the Pi and the servos run from separate USB-C outputs of one power
  bank, grounds joined. The servos go through the DSDE power board (2 A limit)
  into the PCA9685's V+; they never draw from the Pi's 5 V pins.
- **Camera:** a camera model (`pi/vision/`, `training/`) was built and tested
  leave-one-person-out at 48 %, below our pre-set bar, so the final build runs
  with `--vision off`. The code is kept as the explored route.
- Design decisions and the reasons for them: `DECISIONS.md`.

## Repo map

| Folder | Purpose |
|---|---|
| `pi/main.py` | Game loop: the state machine, ties everything together |
| `pi/glove/` | Glove drivers (ADS1115, MPU-6500), flex → shape, IMU pump/beat detection, beckon gesture |
| `pi/fusion.py` | One decision with a confidence score (glove, or glove + camera) |
| `pi/control/` | PCA9685 driver, hand poses and calibration, the hand's moves, policies |
| `pi/display/` | The robot's OLED: driver (`oled.py`) and what it shows (`screen.py`) |
| `pi/config.py`, `pi/clock.py` | All tunable numbers; one shared clock for all timing |
| `pi/tests/` | Unit and contract tests; every hardware part has a fake, so they run on a laptop |
| `pi/vision/`, `pi/audio/` | Camera model and chant detection: explored, not used in the final build |
| `deploy/` | Start the game on boot on the Pi: `run_demo.sh` (the flags), the systemd service, install/uninstall (`deploy/README.md`) |
| `training/` | Offline camera-model training and leave-one-person-out evaluation |
| `tools/` | Calibration (`servo_jog.py`, `calibrate_palm.py`), live views (`glove_live.py`, `imu_live.py`), `fake_game.py`, `mirror_hand.py`, evaluation (`pump_eval.py`) and the portfolio plots (`plot_*.py`) |
| `data/`, `results/` | Sample data and measurement outputs (raw recordings are not in the repo) |
| `DECISIONS.md` | Design decision log |

## Setup

On the Pi (Raspberry Pi OS, Python 3):

    sudo raspi-config                      # Interface Options → enable I2C
    echo "dtoverlay=i2c2-pi5,pins_4_5" | sudo tee -a /boot/firmware/config.txt   # glove on bus 2 (GPIO4 SCL, GPIO5 SDA)
    sudo reboot
    pip install -r pi/requirements.txt

Check the parts: `i2cdetect -y 1` should show 0x40 and 0x3C, `i2cdetect -y 2`
0x48 and 0x68. Calibrate the servos with `tools/servo_jog.py` and the glove with
`tools/glove_live.py` / `tools/calibrate_palm.py`.

Run the demo (or install it to start on boot, `deploy/README.md`):

    bash deploy/run_demo.sh

which runs

    python3 pi/main.py --vision off --glove live --glove-pid p01 --beats imu --start duel --hand real --oled ssd1306 --quiet

On a laptop, with no hardware, the tests and the fake game run as below.

## How to run

The game runs fully on a laptop with fake parts. From the repo root, with the
venv active:

    # replay a recording in real time, with a scripted human (fake vision, fake hand)
    python pi/main.py --audio file data/laptop_audio/p00/voice_20261111-190512.wav --vision-mode scripted

    # live mic; press r/p/s around SHOOT
    python pi/main.py --vision-mode keyboard

    # the first, fixed-time decision, for comparison
    python pi/main.py --audio file data/laptop_audio/p00/voice_20261111-190512.wav --vision-mode scripted --policy fixed

    # on the Pi, once the real parts are written
    python pi/main.py --vision real --hand real

    # score the camera: after each round, type what you really threw
    python pi/main.py --vision real --audio live --hand fake --play-test --person p01

    # decide from the camera and the sensor glove together (pi/fusion.py)
    python pi/main.py --vision real --glove live --glove-pid p01
    python pi/main.py --audio file data/laptop_audio/p00/voice_20261111-190512.wav --vision-mode scripted --glove fake

    # no camera: the glove alone decides and judges (a fallback if the camera fails)
    python pi/main.py --vision off --glove live --glove-pid p01

    # beats and SHOOT from the arm pumps (the IMU on the hand) instead of the chant
    python pi/main.py --beats imu-fake                 # laptop: a fake IMU pumping every 0.5 s
    python pi/main.py --vision real --beats imu        # on the Pi: the MPU-6500

    # the hand counts the rounds itself, on a fixed tempo
    python pi/main.py --beats metronome --bpm 100 --round-gap-s 4

    # just the cue (ROCK, PAPER, SCISSORS, SHOOT! with a beep) and each result, no log lines
    python pi/main.py --beats metronome --quiet

    # on the Pi's screen: a camera window with the model's reading, the cue and the result
    python pi/main.py --vision real --beats metronome --show
    # over SSH with no monitor: the same picture in a laptop browser at http://<pi>:8000
    python pi/main.py --vision real --beats metronome --stream

    # the game on the robot's own 128x64 OLED (check the wiring first: tools/oled_test.py)
    python pi/main.py --hand real --beats metronome --oled ssd1306

    # the demo the robot plays on boot, with no laptop (install it: deploy/README.md)
    bash deploy/run_demo.sh

| Flag | Choices | Default |
|---|---|---|
| `--vision` | `fake`, `real`, `off` (no camera: the glove alone decides and judges; needs `--glove`) | `fake` |
| `--vision-mode` | `random`, `keyboard`, `scripted` (FakeVision) | `random` |
| `--vision-script` | CSV for scripted mode | the demo script for the clip above |
| `--hand` | `fake`, `real` | `fake` |
| `--beats` | where beats and SHOOT come from: `audio` (the chant), `imu` (arm pumps on the MPU-6500, `pi/glove/imu_beats.py`), `imu-fake` (a fake IMU pumping every 0.5 s), `metronome` (the hand counts the rounds, `pi/control/metronome.py`). Only `audio` opens the mic | `audio` |
| `--bpm` | `--beats metronome` only: beats per minute | `120` |
| `--round-gap-s` | `--beats metronome` only: seconds from SHOOT to the next beat 1. Must be longer than RESULT can last (`result_hold_ms` + `deadline_ms` + the slowest throw: 1.5 s with the fake hand), and at least two beats, as READY comes two beats before beat 1 | `3.0` |
| `--audio` | `--beats audio` only: `live` (PS3 Eye mic, else the default mic), or `file PATH` | `live` |
| `--policy` | `hold` (read the throw as it forms), `fixed` | `hold` |
| `--play-test` | ask what you threw after each round and score the camera (`pi/control/README.md`, "Play test") | off |
| `--person` | participant ID for `--play-test`, e.g. `p01` | – |
| `--glove` | `off`, `fake` (the fake glove plays throws by itself), `live` (the ADS1115 on I2C bus 2), fused with the camera (`pi/control/README.md`, "Camera + glove") | `off` |
| `--glove-pid` | whose glove calibration (`data/glove_calib/<pid>.json`); needed for `live` | the fake glove's own volts |
| `--cue` | `on`: on each beat the game counts, ROCK / PAPER / SCISSORS as one big line with a beep (`\a`; over SSH it plays on the laptop), SHOOT! when the clock reaches the predicted SHOOT time, and after each round the result in plain words, e.g. `YOU: rock   HAND: paper   -> HAND WINS` (`pi/control/cue.py`). With `--beats metronome`, also READY two beats before each beat 1 (the first round starts two beats after the game does); `off` | `on` with `--beats metronome`, else `off` |
| `--count-start` | `--beats imu` with `--start fist`/`duel`: after the fist, beat 1 is the first pump after the arm is lifted (`lift`: s = −accel y below −0.15 g for 10 ms, the top of the upward swing; a dip before that is logged and ignored; with no lift within 2 s, the first dip), or the first dip at all (`immediate`, the old way). Measured on the pump logs: `pi/glove/pump.py` | `lift` |
| `--first-to` | `N`: play matches, the first to win N rounds (draws and rounds without a result don't count). The hand wins the match: the OLED shows YOU LOSE with the final score while the hand does its `dismiss()` (READY, wrist to the paper position, fingers open and close four times ending open, READY) and 2 s more; the human wins: YOU WIN, then ...REMATCH with the final score, 3 s. Then 0-0, from where the game started (CHALLENGE ME with `--start duel`, MAKE A FIST with `fist`). One `MATCH` line is printed (also with `--quiet`), and the deciding round's CSV row gets `match_score` and `match_winner`. `0`: no matches | `0` |
| `--start` | how a round starts. `duel`: the human beckons the hand – palm up, both fingers curl and open twice within 2.5 s – the hand beckons back, then each count starts once the glove reads a fist for 0.3 s; `fist`: straight to the fist; `now`: the first beat, as always. With `duel`/`fist` the IMU's beats are ignored until the fist (the first pump after it is beat 1), the metronome starts at the fist, and the cue line and the window show "Challenge me", "Challenge accepted", "Make a fist". `duel` and `fist` need `--glove live`; `duel` also the glove's IMU and its palm calibration (`tools/calibrate_palm.py`) | `now` |
| `--quiet` | hide the log lines, so only the cue, the results and errors show (and the waits for missing hardware, why the game stopped, and a missing OLED); needs the cue on | off |
| `--wait-for-hardware` | if the glove (bus 2: the ADS1115, and the MPU-6500 when it is used) or the PCA9685 (bus 1) isn't there at the start, show NO GLOVE / NO HAND on the OLED and in the log and look again every 3 s instead of stopping; the OLED says BOOTING from the moment it opens until the game begins. For starting on boot (`deploy/`) | off |
| `--stream` | `--vision real` only: serves exactly what `--show` draws as an MJPEG stream at `http://<pi>:8000` (`pi/vision/stream.py`), so a laptop browser can be the demo screen; needs no screen. The game loop only hands the stream a picture to draw (at most every 33 ms), and the drawing and JPEG encoding run in the stream's thread. Stop with Ctrl+C. Anyone on the network can watch | off |
| `--show` | `--vision real` only: a camera window, scaled up 2x, with the model's top label and a bar per class, the cue word large while it is current, the last result and the camera and model fps (`pi/vision/display.py`); with `--beats metronome`, also READY and, between rounds, a thin bar that fills up until the next one starts. Drawn from the game loop at most every 33 ms; q in the window stops the game as Ctrl+C does. Needs a screen: the Pi's desktop, or `DISPLAY=:0` over SSH. Without the game: `tools/camera_view.py` | off |
| `--oled` | `ssd1306` or `sh1106` (the screen's controller): the game, with attitude, on the robot's 128x64 I2C OLED, on bus 1 at 0x3C beside the PCA9685 (`pi/display/`), drawn exactly as `tools/fake_game.py` draws (bright on the panel: 1-bit, no anti-aliasing, DejaVu Sans Bold). Waiting (at the start, between rounds, and in the `--start duel`/`fist` states): the outline evil face, grinning 0.8 s and squinting 0.4 s, with CHALLENGE ME / ACCEPTED / MAKE A FIST small underneath, or with `--start now` the score. Then ROCK / PAPER / SCISSORS / SHOOT! on the beats (READY with the metronome), the hand's throw once SHOOT! has shown for 0.25 s, and after the judge a line of banter (`LOLLL`, `SKILL ISSUE`, `LUCKY`, `...REMATCH`, ...: the `WIN`, `DRAW` and `LOSE` lists at the top of `pi/display/screen.py`), never the same twice in a row, held for the result time with the score small underneath (`HAND 3  YOU 1`). It gets the same events as the cue line (plus `thrown`, which the cue line doesn't print), so the game doesn't change; it draws and sends from threads of its own, sharing the bus lock with the PCA9685 32 bytes at a time. Without the screen (or smbus2 or Pillow) it warns once and plays on. Which controller, and the face: `tools/oled_test.py` | `off` |
| `--judge` | who judges the human's throw for win/lose: `camera`, `glove` (alone), `fused` (both, `pi/fusion.py`), or `auto`: the glove with `--vision off`, fused with a camera and a glove, else the camera. `glove`/`fused` need `--glove`; `camera`/`fused` need a camera | `auto` |

It prints every event (beats, state changes, decisions, hand commands), a summary
per round, and writes `results/game_<date>.csv` (columns in
`pi/control/README.md`). Ctrl+C stops it safely, and so does SIGTERM (`systemctl stop`,
a shutdown): the hand to REST, the OLED off, the CSV closed. All settings are in
`pi/config.py`.

Tests, no mic, camera or hand needed (from `pi/`):

    cd pi
    python -m unittest -v

## Swapping in a real part

`main.py` never changes: each real part is one file plus one flag.

1. **Write the class.** The hand is `RealHand` in `pi/control/real_hand.py`
   (spec: "Hand interface spec" in `pi/control/README.md`). Vision is
   `RealVision` in `pi/vision/real_vision.py`, written: it needs the model,
   trained on the laptop with `python training/train_final.py` and copied to
   `pi/vision/model_hog_lr.npz` on the Pi (`pi/vision/README.md`, "RealVision").
   Keep the constructor argument-free.
2. **Pass the contract tests on the Pi**, from `pi/`. They are the same tests
   the fakes pass:

       RPS_REAL_HAND=1 python -m unittest tests.test_hand_contract -v      # the hand WILL move
       RPS_REAL_VISION=1 python -m unittest tests.test_vision_contract -v

3. **Try it with the other part still fake**, e.g.
   `python pi/main.py --hand real --audio file <clip.wav> --vision-mode scripted`,
   and check the timing log.
4. **Set the timing.** For the hand, measure `estimated_move_time_s()`. For vision,
   measure when gestures become readable (`tools/README.md`, "gesture_onset")
   and set `hold_ms`, `rock_hold_ms` and `deadline_ms` in `pi/config.py`.
5. **Play** with `--hand real` / `--vision real`.
