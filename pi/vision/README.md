# pi/vision/

Captures frames from the PS3 Eye (target 120 fps at 320x240) and runs the small
custom model to predict the throw before it lands.

Planned files:
- `capture` – PS3 Eye frame grabbing at 120 fps
- `preprocess` – crop / resize / normalise frames for the model
- `inference` – load exported model and predict the throw
