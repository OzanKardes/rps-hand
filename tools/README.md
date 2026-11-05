# tools/

Helper scripts used during data collection and testing.

Files:
- `record_pi.py` – **the dataset recorder**. Runs on the Pi with the PS3 Eye
  (via `pi/vision/capture.Camera`) and an on-screen ROCK / PAPER / SCISSORS /
  SHOOT metronome; optional mic onsets via `pi/audio/trigger.Trigger`
- `record.py` – laptop-webcam prototype of the recorder (not for the real dataset)
- `labelling` (planned) – label / check recorded clips
- `latency` (planned) – measure end-to-end latency (camera → prediction → servo)

## Recording on the Pi

On the Pi desktop (e.g. via Raspberry Pi Connect), from the repo root with the
pi/ venv active:

    python tools/record_pi.py --person p01                # 30 clips per label, 120 bpm
    python tools/record_pi.py --person p01 --reps 10 --bpm 100 --no-audio

Each round: `NEXT: <LABEL>` (decide your throw) → ROCK, PAPER, SCISSORS, SHOOT
on successive beats (pump your fist, throw on SHOOT; for idle keep the hand
still). Then SPACE keep, R redo, Q quit. Clips under 100 fps or brightness 60
are flagged.

Output: `data/raw/<person>/<label>_<NNN>.npz` with `frames` (N×240×320 uint8
greyscale), `timestamps`, `frame_ids`, `cue_times`, `audio_onsets` (all
`time.monotonic`), plus one line per clip in `data/raw/<person>/meta.jsonl`.
