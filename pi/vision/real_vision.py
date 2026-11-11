"""RealVision: the PS3 Eye and the trained model behind the Vision interface.

NOT WRITTEN YET - each method raises NotImplementedError with what to do.

The plan (TODO, once the model is exported):
  1. __init__: load the model from MODEL_PATH. Don't open the camera yet.
  2. start(): open vision.capture.Camera() and start a daemon thread running a loop:
         frame, t, last_id = cam.read(newer_than=last_id)   # waits for a NEW frame
         x = preprocess(frame)                              # as in training
         probs = model(x)                                   # {label: p} over LABELS
         with self._lock:
             self._latest = GesturePrediction.from_probs(probs, t_capture=t)
     t is the frame's own time.monotonic() timestamp from Camera - NOT the time
     inference finished - so the game can tell how old a reading is.
  3. latest(): return self._latest under the lock (None before the first). Never
     wait for a frame or for the model here: the game calls it every 5 ms.
  4. stop(): stop the loop, join the thread, cam.close(). Safe to call twice.

Then check it on the Pi (needs the camera, moves nothing):
    cd pi
    RPS_REAL_VISION=1 python -m unittest tests.test_vision_contract -v
and play with:  python pi/main.py --vision real
"""

from vision.gesture import Vision

MODEL_PATH = None  # TODO: path to the exported model file


class RealVision(Vision):
    """PS3 Eye + model. Constructed with no arguments by main.py."""

    def start(self):
        raise NotImplementedError(
            "TODO RealVision.start() in pi/vision/real_vision.py: open vision.capture.Camera(), "
            "load the model, and start a background thread that turns each new frame into "
            "GesturePrediction.from_probs(probs, t_capture=<the frame's timestamp>).")

    def stop(self):
        raise NotImplementedError(
            "TODO RealVision.stop() in pi/vision/real_vision.py: stop the thread, join it and "
            "close the camera; must be safe to call twice.")

    def latest(self):
        raise NotImplementedError(
            "TODO RealVision.latest() in pi/vision/real_vision.py: return the newest stored "
            "GesturePrediction (None before the first) without waiting.")
