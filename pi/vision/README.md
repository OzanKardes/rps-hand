# pi/vision/

Captures frames from the PS3 Eye (320x240, YUYV, ~147 fps measured) and runs
the small custom model to predict the throw before it lands.

Files:
- `capture.py` – `Camera` class: opens the PS3 Eye, applies manual exposure
  with `v4l2-ctl`, keeps only the latest frame in a background thread
- `gesture.py` – the `Vision` interface and `GesturePrediction`, what the game
  needs from any gesture recogniser
- `fake_vision.py` – `FakeVision`: random, keyboard or scripted gestures, so the
  game runs without a camera or model
- `no_vision.py` – `NoVision`: `main.py --vision off`, no camera at all
  (`latest()` is always None), so the glove decides and judges alone
- `real_vision.py` – `RealVision`: camera + model, **not written yet** (TODO in the file)
- `scripts/demo_190512.csv` – the scripted human for
  `data/laptop_audio/p00/voice_20261111-190512.wav`
- `preprocess` (planned) – greyscale / crop / normalise frames for the model
- `inference` (planned) – load exported model and predict the throw

## The Vision interface

The game only ever calls `start()`, `stop()` and `latest()`. `latest()` returns
the newest `GesturePrediction`, or None before the first:

| Field | Meaning |
|---|---|
| `label` | `rock`, `paper`, `scissors` or `none`: the most likely class |
| `probs` | a probability for each of the four labels, summing to 1 |
| `confidence` | `probs[label]` |
| `t_capture` | `time.monotonic()` when the **frame** was captured, not when inference finished |

Build one with `GesturePrediction.from_probs(probs, t)` (a model that outputs
probabilities) or `from_label(label, confidence, t)` (one that only outputs a
label). Rules every implementation follows, checked by
`tests/test_vision_contract.py`: `latest()` never waits for the camera or model;
`t_capture` is on `time.monotonic()` and never goes backwards; `stop()` can be
called twice.

The game reads `latest()` every 5 ms around SHOOT. A reading is unusable if it is
older than 100 ms, "none", or below 0.6 confidence (`pi/config.py`).

## FakeVision

`python pi/main.py --vision-mode random|keyboard|scripted` (from the repo root):

- `random` – a new random gesture every 0.4 s
- `keyboard` – r / p / s for rock / paper / scissors, n for none; it stays until
  the next key. Hold r (rock) through the chant like a pumping fist, and press
  p or s around SHOOT
- `scripted` – rows of `time_s,label,confidence` from a CSV (`--vision-script`;
  the default is the demo script). `time_s` counts from the start of the run,
  which with `--audio file` is the start of the recording. The label `freeze`
  stalls the camera until the next row, so the last frame goes stale.

Like the real camera it delivers frames at 120 fps, each ready 15 ms after
capture.

## Writing RealVision

The steps are in the docstring of `real_vision.py`: a background thread reads
each new frame from `Camera`, runs the model and stores
`GesturePrediction.from_probs(probs, t_capture=frame_timestamp)`; `latest()`
just returns it. Then, on the Pi with the camera plugged in, from `pi/`:

    RPS_REAL_VISION=1 python -m unittest tests.test_vision_contract -v

and play with `python pi/main.py --vision real`.

## Test capture

Needs `v4l-utils` (`sudo apt install v4l-utils`). From the `pi/` folder with the
venv active:

    python vision/capture.py

Prints delivered fps over ~5 s, mean brightness, and whether each camera
control was applied.
