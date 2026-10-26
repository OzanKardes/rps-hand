# rps-hand

A robotic hand that plays rock-paper-scissors and always wins, by predicting the
opponent's throw from early hand motion.

## Architecture

Everything runs in Python on a Raspberry Pi 5. Training happens offline on a laptop.

```
 PS3 Eye camera              PS3 Eye mic array / USB mic
 (120 fps, 320x240)          "rock, paper, scissors, shoot"
        │ frames                        │ audio
        ▼                               ▼
┌───────────────────────────────────────────────────────────┐
│ Raspberry Pi 5 (Python)                                   │
│                                                           │
│  vision/                  audio/                          │
│  capture → preprocess →   cadence / onset detection       │
│  model inference                                          │
│        │ predicted throw        │ "shoot" timing          │
│        └──────────┬─────────────┘                         │
│                   ▼                                       │
│  control/  state machine:                                 │
│            idle twitch → listening → shoot → smug → reset │
│            servo driver (hardware PWM on GPIO)            │
└───────────────────┬───────────────────────────────────────┘
        ▲           │ PWM
        │           ▼
        │      Servos → hand ◀── separate 5V 3A supply (shared ground)
        │ exported model
┌─────────────────────────┐
│ Laptop (Python)         │
│ offline training        │
└─────────────────────────┘
```

Power: the Pi runs on its own supply; the servos run on a separate 5V 3A supply
with a shared ground. A PCA9685 PWM board is the fallback if GPIO PWM timing
proves messy.

## Repo map

| Folder       | Purpose                                              |
|--------------|------------------------------------------------------|
| `pi/vision/` | Capture, preprocessing, inference                    |
| `pi/audio/`  | Cadence / onset detection                            |
| `pi/control/`| State machine, servo driver                          |
| `training/`  | Dataset loader, model, train/eval, export            |
| `tools/`     | Data logger, labelling, latency measurement          |
| `data/`      | Raw data (gitignored except `data/sample/`)          |
| `results/`   | Plots and measurement outputs                        |
| `AI_USE.md`  | Log of AI tool use                                   |
| `DECISIONS.md` | Design decision log                                |

## Setup

TODO

## How to run

TODO
