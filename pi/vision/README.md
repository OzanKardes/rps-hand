# pi/vision/

Captures frames from the PS3 Eye (320x240, YUYV, ~147 fps measured) and runs
the small custom model to predict the throw before it lands.

Files:
- `capture.py` – `Camera` class: opens the PS3 Eye, applies manual exposure
  with `v4l2-ctl`, keeps only the latest frame in a background thread
- `preprocess` (planned) – greyscale / crop / normalise frames for the model
- `inference` (planned) – load exported model and predict the throw

## Test capture

Needs `v4l-utils` (`sudo apt install v4l-utils`). From the `pi/` folder with the
venv active:

    python vision/capture.py

Prints delivered fps over ~5 s, mean brightness, and whether each camera
control was applied.
