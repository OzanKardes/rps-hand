"""Voice trigger: counts "rock, paper, scissors" and confirms "shoot" by its "sh".

How it works, on 10 ms frames mixed to mono:
    1. Measure the background noise floor (RMS) for the first 0.5 s, then keep
       following it: quickly when it gets quieter, slowly when it gets louder,
       so speech can't drag it up.
    2. A beat starts when the RMS jumps well above the floor. Once the tempo is
       known, an onset sooner than GAP_FRACTION of a beat is taken as the second
       syllable of "pa-per" or "scis-sors", not as a new beat.
    3. After 3 beats, the 4th must land near its predicted time. Its first frames,
       plus a few just before the onset, must sound like "sh" and not "s":
       many zero crossings, and energy mostly at 2-5 kHz rather than above 5 kHz.
    4. A SHOOT is followed by a short lockout, so the end of the word can't
       start a new count.

ShootDetector needs only numpy. Listener runs it live on the PS3 Eye mic with
sounddevice, in the audio callback thread, and puts what it hears on a queue.

Run from the pi/ folder with the venv active:
    python audio/cadence.py                        # live, PS3 Eye found by name
    python audio/cadence.py --device "USB Audio"   # another mic (name substring)
    python audio/cadence.py --record --person p01  # live, and save the raw audio
    python audio/cadence.py --file clip.wav        # offline test on a recording
    python audio/cadence.py --list                 # list audio input devices
"""

import argparse
import queue
import sys
import time
import wave
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np

PI = Path(__file__).resolve().parent.parent  # the pi/ folder
REPO = PI.parent
sys.path.insert(0, str(PI))  # so "audio.trigger" imports whether run as a script or imported

# ----------------------------- TUNABLES ------------------------------------
SAMPLE_RATE = 16000        # PS3 Eye is natively 16 kHz
FRAME_MS = 10              # analysis frame length (one audio block)
CALIBRATE_MS = 500         # initial quiet period to measure the noise floor

ONSET_RATIO = 4.0          # beat starts when RMS > noise * this
RELEASE_RATIO = 2.0        # beat ends when RMS < noise * this
ABS_MIN_RMS = 0.003        # ignore anything quieter than this (float audio, -1..1)
NOISE_FALL = 0.05          # per frame: the floor follows quieter sound quickly (~0.2 s)...
NOISE_RISE = 0.004         # ...and louder sound slowly (~2.5 s), so speech can't raise it
MIN_NOISE = 1e-5           # stops the floor reaching zero in digital silence

MIN_GAP_MS = 150           # shortest gap between beats while the tempo is unknown
GAP_FRACTION = 0.6         # once known, ignore onsets sooner than this x the beat gap
MAX_BEAT_MS = 800          # force a beat to end if it drags on (steady noise)
RESET_MS = 1500            # forget the count if nobody chants for this long
TIMING_TOL = 0.4           # SHOOT must land within this x the beat gap of its predicted time
LOCKOUT_MS = 800           # ignore all onsets for this long after a SHOOT

BEATS_BEFORE_SHOOT = 3     # rock, paper, scissors
PRE_ROLL_FRAMES = 10       # frames before the onset also checked, in case only the vowel
                           # was loud enough to start the beat (100 ms covers a whole "sh")
CHECK_FRAMES = 2           # frames after the onset frame; SHOOT is decided ~30 ms after onset
SH_MIN_FRAMES = 2          # "sh"-like frames needed to confirm SHOOT
ZCR_MIN = 0.25             # zero crossings per sample (vowels ~0.05-0.15, "sh" ~0.3+)
SH_LOW_HZ = 2000           # "sh" has most of its energy between SH_LOW_HZ...
S_SPLIT_HZ = 5000          # ...and S_SPLIT_HZ; "s" has most of its energy above it
SH_RATIO_MIN = 0.5         # fraction of a frame's energy that must be in that band
# ---------------------------------------------------------------------------


def frame_kind(x, window, freqs):
    """Classify one frame as "sh", "s" or "other", and return its features for tuning."""
    zcr = float(np.mean(np.abs(np.diff(np.sign(x)))) / 2.0)
    spec = np.abs(np.fft.rfft(x * window)) ** 2
    total = spec.sum() + 1e-12
    sh = float(spec[(freqs >= SH_LOW_HZ) & (freqs < S_SPLIT_HZ)].sum() / total)
    s = float(spec[freqs >= S_SPLIT_HZ].sum() / total)
    if zcr < ZCR_MIN:
        kind = "other"  # voiced sound (a vowel) or hum
    elif s >= sh and sh + s >= SH_RATIO_MIN:
        kind = "s"      # hiss mostly above S_SPLIT_HZ, as at the start of "scissors"
    elif sh >= SH_RATIO_MIN:
        kind = "sh"
    else:
        kind = "other"
    return kind, zcr, sh, s


class ShootDetector:
    """Counts beats and confirms SHOOT. Feed it frames in time order with process().

    Callbacks, all optional, with times on whatever clock process() is given:
        on_beat(t, n, predicted_shoot)  beat n started at t. predicted_shoot is None
                                        until the tempo is known (for beat 4 it is t).
        on_shoot(t, detected_at)        "sh" started at about t and was confirmed at
                                        detected_at.
        on_reject(t, reason)            a possible SHOOT at t was turned down (for tuning).

    recover_missed_beat: also accept SHOOT as the 3rd beat, if it is on time and
    sounds like "sh", for when one beat was too quiet to count. Off by default
    until the "sh"/"s" split has been checked on recordings.
    """

    def __init__(self, sr, on_beat=None, on_shoot=None, on_reject=None,
                 recover_missed_beat=False):
        """Set up an empty detector for audio at sample rate sr."""
        self.sr = sr
        self.frame_len = sr * FRAME_MS // 1000
        self.on_beat = on_beat or (lambda t, n, predicted_shoot: None)
        self.on_shoot = on_shoot or (lambda t, detected_at: None)
        self.on_reject = on_reject or (lambda t, reason: None)
        self.recover_missed_beat = recover_missed_beat
        self.window = np.hanning(self.frame_len)
        self.freqs = np.fft.rfftfreq(self.frame_len, 1.0 / sr)

        self.noise = None                 # noise floor RMS; None while calibrating
        self.calib = []
        self.in_beat = False
        self.beat_start = -np.inf
        self.last_onset = -np.inf
        self.lockout_until = -np.inf
        self.beats = []                   # onset times of the beats counted so far
        self.recent = deque(maxlen=PRE_ROLL_FRAMES)  # (t, frame, rms) just before now
        self.check = None                 # frames collected for a pending "sh" check
        self.check_left = 0               # frames still to collect for it

    def process(self, x, t):
        """Feed one mono frame of frame_len samples whose first sample was captured at time t."""
        if len(x) != self.frame_len:
            raise ValueError(f"expected {self.frame_len} samples, got {len(x)}")
        x = x - x.mean()  # remove any DC offset, which would hide zero crossings
        e = float(np.sqrt(np.mean(x ** 2)))
        frame = (t, x, e)

        # 1. Noise floor calibration.
        if self.noise is None:
            self.calib.append(e)
            if len(self.calib) >= CALIBRATE_MS // FRAME_MS:
                self.noise = max(float(np.median(self.calib)), MIN_NOISE)
            self.recent.append(frame)
            return

        # 2. A pending "sh" check on a possible SHOOT.
        if self.check is not None:
            self.check.append(frame)
            self.check_left -= 1
            if self.check_left == 0:
                self._check_shoot(t + len(x) / self.sr)

        # 3. Onset / release logic.
        threshold = max(self.noise * ONSET_RATIO, ABS_MIN_RMS)
        if self.in_beat:
            too_long = (t - self.beat_start) * 1000 > MAX_BEAT_MS
            if e < self.noise * RELEASE_RATIO or too_long:
                self.in_beat = False
                if too_long:  # steady loud sound: treat it as the new background
                    self.noise = max(self.noise, e / ONSET_RATIO)
        elif e > threshold:
            if t < self.lockout_until or (t - self.last_onset) < self._min_gap():
                # Too soon for a new beat (e.g. "per" in "paper"): carry on the last one,
                # so a new beat can only start after the sound has died down again.
                self.in_beat, self.beat_start = True, t
            else:
                self._onset(frame)
        else:
            # Only frames below the threshold, outside beats, update the floor.
            rate = NOISE_FALL if e < self.noise else NOISE_RISE
            self.noise = max(self.noise + rate * (e - self.noise), MIN_NOISE)

        self.recent.append(frame)

    def _mean_gap(self):
        """Mean time between the beats counted so far, or None with fewer than 2."""
        return float(np.mean(np.diff(self.beats))) if len(self.beats) >= 2 else None

    def _min_gap(self):
        """Shortest allowed time between beats, in seconds."""
        gap = self._mean_gap()
        return MIN_GAP_MS / 1000 if gap is None else max(MIN_GAP_MS / 1000, GAP_FRACTION * gap)

    def _onset(self, frame):
        """Count a new beat, and start the "sh" check if it could be SHOOT."""
        t = frame[0]
        self.in_beat, self.beat_start = True, t
        if self.beats and (t - self.beats[-1]) * 1000 > RESET_MS:
            self.beats = []  # nobody chanted for a while: start counting again
        n = len(self.beats) + 1
        gap = self._mean_gap()

        # A possible SHOOT is beat 4 (or beat 3 with recovery on) and must be on time.
        might_be_shoot = n == BEATS_BEFORE_SHOOT + 1 or (
            self.recover_missed_beat and n == BEATS_BEFORE_SHOOT)
        if might_be_shoot:
            off_by = t - (self.beats[-1] + gap)  # gap is known: at least 2 beats so far
            if abs(off_by) > TIMING_TOL * gap:
                might_be_shoot = False
                if n == BEATS_BEFORE_SHOOT + 1:
                    self.on_reject(t, f"off the beat by {off_by * 1000:+.0f} ms")
                    self.beats, n = [], 1  # the chant broke: count this as a new beat 1

        self.beats.append(t)
        self.last_onset = t
        gap = self._mean_gap()
        predicted = None if gap is None else t + (BEATS_BEFORE_SHOOT + 1 - n) * gap
        self.on_beat(t, n, predicted)

        if might_be_shoot:
            # Include the frames just before the onset: a quiet "sh" may come before the
            # vowel that actually crossed the threshold.
            self.check = list(self.recent) + [frame]
            self.check_left = CHECK_FRAMES

    def _check_shoot(self, detected_at):
        """Decide whether the collected frames start with "sh"; fire on_shoot or on_reject."""
        frames, self.check = self.check, None
        onset = self.beats[-1]
        # Only frames clearly above the background say anything about the sound.
        loud = [(t, x) for t, x, e in frames if e >= self.noise * RELEASE_RATIO]
        kinds = [(t,) + frame_kind(x, self.window, self.freqs) for t, x in loud]
        sh_times = [k[0] for k in kinds if k[1] == "sh"]
        n_s = sum(k[1] == "s" for k in kinds)

        if len(sh_times) >= SH_MIN_FRAMES and len(sh_times) > n_s:
            self.beats = []
            self.lockout_until = detected_at + LOCKOUT_MS / 1000
            self.on_shoot(sh_times[0], detected_at)
            return

        if kinds:  # mean features of the loud frames, to help tune the thresholds
            zcr, sh, s = np.mean([k[2:] for k in kinds], axis=0)
            features = f"; mean zcr {zcr:.2f}, 2-5 kHz {sh:.2f}, >5 kHz {s:.2f}"
        else:
            features = ""
        self.on_reject(onset, f"not sh ({len(sh_times)} sh-like, {n_s} s-like of "
                              f"{len(loud)} loud frames{features})")
        # Keep the last 3 beats, so the next on-time onset can be SHOOT.
        self.beats = self.beats[-BEATS_BEFORE_SHOOT:]


class Listener:
    """Runs a ShootDetector live on the PS3 Eye mic, in sounddevice's callback thread.

    What it hears goes on self.events as tuples, timed with time.monotonic() (the
    same clock as vision.capture.Camera):
        ("beat", t, n, predicted_shoot)
        ("shoot", t, detected_at)
        ("reject", t, reason)
    The callbacks only put items on the queue, so the audio thread is never held up.
    With keep_raw=True every raw block also goes on self.raw (for --record).
    """

    def __init__(self, device_name="USB Camera", fallback_index=None,
                 recover_missed_beat=False, keep_raw=False):
        """Find the mic and set up the detector. Call start() to begin listening."""
        import sounddevice as sd  # imported here so --file works with numpy only
        from audio.trigger import find_input_device
        self._sd = sd
        self.device = find_input_device(device_name, fallback_index)
        info = sd.query_devices(self.device)
        self.name = info["name"]
        # Use up to 4 channels: the PS3 Eye has 4, a plain USB mic may have 1.
        self.channels = min(4, info["max_input_channels"])
        self.events = queue.Queue()
        self.raw = queue.Queue() if keep_raw else None
        self.detector = ShootDetector(
            SAMPLE_RATE,
            on_beat=lambda t, n, predicted: self.events.put(("beat", t, n, predicted)),
            on_shoot=lambda t, detected_at: self.events.put(("shoot", t, detected_at)),
            on_reject=lambda t, reason: self.events.put(("reject", t, reason)),
            recover_missed_beat=recover_missed_beat)
        self.blocks = 0      # audio blocks received (100 per second if none are lost)
        self.overflows = 0   # blocks flagged by PortAudio as coming after dropped audio
        self._stream = None

    def _callback(self, indata, frames, time_info, status):
        """Called by sounddevice for every 10 ms block: timestamp it and run the detector."""
        now = time.monotonic()
        self.blocks += 1
        if status.input_overflow:
            self.overflows += 1
        # How long ago was this block's first sample captured? PortAudio gives both
        # times on its own clock, so their difference carries over to time.monotonic().
        ago = time_info.currentTime - time_info.inputBufferAdcTime
        if not 0 < ago < 0.5:  # some drivers report 0 for both: estimate from the latency
            ago = frames / SAMPLE_RATE + self._stream.latency
        if self.raw is not None:
            self.raw.put(indata.copy())
        self.detector.process(indata.mean(axis=1), now - ago)

    def start(self):
        """Open the input stream (low latency, callback mode) and start listening."""
        self._stream = self._sd.InputStream(
            device=self.device, channels=self.channels, samplerate=SAMPLE_RATE,
            blocksize=self.detector.frame_len, dtype="float32", latency="low",
            callback=self._callback)
        self._stream.start()

    def stop(self):
        """Stop listening and close the stream."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()


# ----------------------------- command line --------------------------------
def describe(event, t0):
    """Return one printable line for a queue event, with times relative to t0."""
    kind, t = event[0], event[1] - t0
    if kind == "beat":
        predicted = event[3]
        when = "" if predicted is None else f", SHOOT expected at {predicted - t0:.3f}s"
        return f"[{t:7.3f}s] beat {event[2]}{when}"
    if kind == "shoot":
        delay = (event[2] - event[1]) * 1000
        return f"[{t:7.3f}s] >>> SHOOT (confirmed {delay:.0f} ms after the 'sh' started)"
    return f"[{t:7.3f}s] not SHOOT: {event[2]}"


def confirm_consent(person):
    """Ask for consent before recording; exit if it isn't given (as in tools/record_pi.py)."""
    answer = input(f"Does {person} consent to having their voice recorded "
                   "for this project? (y/n): ")
    if answer.strip().lower() != "y":
        print("No consent given - exiting without recording.")
        sys.exit(0)


def run_file(path, recover_missed_beat):
    """Run the detector over a 16-bit WAV file and print what it hears."""
    with wave.open(path, "rb") as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        sys.exit("Only 16-bit PCM WAV supported.")
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    audio = audio.reshape(-1, ch).mean(axis=1)  # mix to mono, as the live mode does
    print(f"[file] {path}: {sr} Hz, {ch} ch, {len(audio) / sr:.2f}s")

    events = []
    det = ShootDetector(sr, recover_missed_beat=recover_missed_beat,
                        on_beat=lambda t, n, p: events.append(("beat", t, n, p)),
                        on_shoot=lambda t, at: events.append(("shoot", t, at)),
                        on_reject=lambda t, why: events.append(("reject", t, why)))
    n = det.frame_len
    for i in range(0, len(audio) - n + 1, n):  # times are seconds from the file start
        det.process(audio[i:i + n], i / sr)
    print(f"[calib] noise floor RMS = {det.noise:.5f}" if det.noise else "[calib] file too short")
    for event in events:
        print(describe(event, 0.0))


def to_int16(block):
    """Convert a float32 block (-1..1) to 16-bit PCM bytes for the WAV file."""
    return np.round(np.clip(block, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def run_live(args):
    """Listen on the mic, print beats and SHOOTs, and optionally record the raw audio."""
    if args.record:
        confirm_consent(args.person)  # before the mic is opened
    listener = Listener(args.device, recover_missed_beat=args.recover_missed_beat,
                        keep_raw=args.record)
    print(f"[live] {listener.name} | {listener.channels} ch @ {SAMPLE_RATE} Hz | Ctrl+C to stop")

    wav, path = None, None
    if args.record:
        folder = Path(args.out) / args.person
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"voice_{datetime.now():%Y%m%d-%H%M%S}.wav"
        wav = wave.open(str(path), "wb")
        wav.setnchannels(listener.channels)  # keep every mic channel, not just the mix
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        print(f"[record] saving to {path}")

    print(f"[live] stay quiet for {CALIBRATE_MS} ms while calibrating...")
    t0 = time.monotonic()
    floor_shown, overflows_shown = False, 0
    try:
        with listener:
            try:
                while True:
                    try:
                        print(describe(listener.events.get(timeout=0.1), t0))
                    except queue.Empty:
                        pass
                    while wav is not None and not listener.raw.empty():
                        wav.writeframes(to_int16(listener.raw.get()))
                    if not floor_shown and listener.detector.noise is not None:
                        print(f"[calib] noise floor RMS = {listener.detector.noise:.5f}")
                        floor_shown = True
                    if listener.overflows > overflows_shown:
                        overflows_shown = listener.overflows
                        print(f"[warn] input overflow (dropped audio), {overflows_shown} so far")
            except KeyboardInterrupt:
                print("\nstopped.")
    finally:
        if wav is not None:
            while not listener.raw.empty():  # blocks that arrived just before the stream stopped
                wav.writeframes(to_int16(listener.raw.get()))
            seconds = wav.getnframes() / SAMPLE_RATE
            wav.close()
            gaps = (f"; {listener.overflows} overflows, so the file has gaps"
                    if listener.overflows else "")
            print(f"[record] saved {seconds:.1f}s to {path}{gaps}")


def list_devices():
    """Print the audio input devices."""
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            print(f"{i:3d}  {d['name']}  ({d['max_input_channels']} ch, "
                  f"{d['default_samplerate']:.0f} Hz)")


def main():
    """Parse the command line and run the chosen mode."""
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", help="16-bit WAV file to analyse offline (numpy only)")
    ap.add_argument("--device", default="USB Camera",
                    help="substring of the input device name (default: the PS3 Eye)")
    ap.add_argument("--list", action="store_true", help="list input devices")
    ap.add_argument("--record", action="store_true",
                    help="also save the raw audio as a WAV (asks for consent first)")
    ap.add_argument("--person", help="participant ID for --record, e.g. p01")
    ap.add_argument("--out", default=str(REPO / "data" / "raw"),
                    help="output root folder for --record (default data/raw)")
    ap.add_argument("--recover-missed-beat", action="store_true",
                    help="also accept SHOOT as beat 3 if one beat was missed (experimental)")
    args = ap.parse_args()
    if args.record and not args.person:
        ap.error("--record needs --person")
    if args.record and args.file:
        ap.error("--record works in live mode only")

    if args.list:
        list_devices()
    elif args.file:
        run_file(args.file, args.recover_missed_beat)
    else:
        run_live(args)


if __name__ == "__main__":
    main()
