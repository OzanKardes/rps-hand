# rps-hand

A robotic hand that plays rock-paper-scissors and always wins, by predicting the
opponent's throw from early hand motion.

## Architecture

```
   Camera (~120 fps)
        │ frames
        ▼
┌─────────────────────────┐        UART         ┌──────────────────────────────┐
│ Raspberry Pi 5          │ ──── prediction ──▶ │ Bela Gem (C++)               │
│ capture → preprocess →  │                     │ audio cadence detection      │
│ CNN inference           │                     │ state machine:               │
└─────────────────────────┘                     │  idle twitch → listening →   │
        ▲                                       │  shoot → smug → reset        │
        │ exported model                        │ servo control → hand         │
┌─────────────────────────┐                     └──────────────────────────────┘
│ Laptop (Python)         │                                ▲
│ offline training        │                                │ "rock, paper,
└─────────────────────────┘                          microphone  scissors, shoot"
```

## Repo map

| Folder       | Purpose                                              |
|--------------|------------------------------------------------------|
| `pi/`        | Capture, preprocessing, inference, UART send         |
| `bela/`      | Audio cadence, state machine, servo control          |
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
