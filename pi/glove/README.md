# pi/glove/

The opponent's sensor glove: a flex sensor on the index and the ring finger,
read by an ADS1115 ADC over I2C, and turned into rock / paper / scissors with a
confidence, a score per gesture and timestamps. Until the hardware arrives,
everything runs and is tested on a laptop with a fake glove (the dry run).
In the game it is off unless `main.py` is given `--glove fake` or `--glove live
--glove-pid p01`; then `pi/fusion.py` combines it with the camera
(`pi/control/README.md`, "Camera + glove").

Files:
- `ads1115.py` – the register-level ADS1115 driver (smbus2 only), with a dry run
- `fake_glove.py` – `FakeGlove`: plays paper → rock → scissors … with 100–200 ms
  ramps and a little noise, and can fake a fault; the same `read_volts()` as the driver
- `flex.py` – the logic: calibration, bend, hysteresis, shape, confidence,
  scores, hold time, faults, and `Glove`, the background sampler with `latest()`
- `tools/glove_live.py` – calibrate a person, and the live view
- `tests/test_glove.py` – all of the above, on a pretend bus and a pretend clock

## Wiring

ADS1115 at address 0x48 (ADDR to GND), on I2C bus 1 for now (`/dev/i2c-1`:
GPIO2 SDA, GPIO3 SCL), shared with the PCA9685 at 0x40. The bus is a parameter
(`--bus N`, `ADS1115(bus=N)`), since the glove will move to its own bus later.
`i2cdetect -y 1` should list `48`.

| ADS1115 pin | Goes to |
|---|---|
| VDD | Pi 3.3 V |
| GND | Pi GND, and the bottom of both 47k resistors |
| SCL | GPIO3 (SCL) |
| SDA | GPIO2 (SDA) |
| ADDR | GND → address 0x48 |
| A0 | index finger: its divider's middle node |
| A1 | ring finger: its divider's middle node |
| A2, A3, ALERT | not connected |

Each finger is a voltage divider:

    3.3 V ── flex sensor ──┬── 47k ── GND
                           └── A0 (index) or A1 (ring)

| Finger | Flex sensor | Volts at A0/A1 |
|---|---|---|
| straight | ~25k | 3.3 × 47 / (47 + 25) ≈ 2.15 V |
| bent (fist) | ~60–110k | ~1.45–0.99 V, ~1.1 V typical |
| sensor disconnected | open circuit | 0 V: the 47k pulls it down → **fault** below 0.3 V |
| 47k missing | – | ~3.3 V: nothing pulls it down → **fault** above 3.1 V |

The voltage falls as the finger bends, but nothing relies on that: the
calibration works whichever way it moves. Power the ADS1115 from 3.3 V: an
input must never go above VDD + 0.3 V. The ±4.096 V range is the smallest that
covers 0–3.3 V (125 µV per count).

**How a sample is read.** Single-shot conversions at 860 samples/s, A0 then A1:
write the config register (the input, ±4.096 V, single-shot, 860 SPS,
comparator off, "start"), wait one conversion (1.16 ms), check the "done" bit,
read the 16-bit result. One sample = both fingers, so `rate_hz` is the rate
*per finger*. Each finger takes ~2.6 ms on a 100 kHz bus (the Pi's default),
so expect roughly **190 Hz per finger**, or ~300 Hz at 400 kHz. These are
estimates from the bus timing: measure it (below).

**Dry run.** Without smbus2 or `/dev/i2c-<bus>` (a laptop), or with `--dry-run`,
the tools use `FakeGlove` instead of the chip. On a Pi where nothing answers at
0x48 it stops with "ADS1115 not found at 0x48 on bus 1: check
SDA/SCL/VDD/GND/ADDR", unless `--dry-run` was passed.

## Calibrate (once per person, and after refitting the glove)

From the repo root, with the venv active:

    python tools/glove_live.py calibrate --pid p01

It asks for an open hand (fingers straight), then a fist; press Enter, keep
still, and it records each for 2 s (`glove_calib_s`) and keeps each finger's
median. It prints the volts, the spread (how much the hand moved) and which way
each finger's voltage goes, and refuses if a finger reads as a fault or changed
less than 0.2 V (`glove_min_span_v`). Saved to `data/glove_calib/p01.json`
(the participant IDs match `tools/record_pi.py`). Like the recordings, it stays
out of git (`data/` is ignored).

## Live view

    python tools/glove_live.py live --pid p01                 # Ctrl+C to stop
    python tools/glove_live.py live --pid p01 --log run.csv   # also log every sample
    python tools/glove_live.py --dry-run                      # the fake glove, no --pid needed
    python tools/glove_live.py --dry-run --fault              # its ring sensor drops out for 2 s in every 6 s

A new line 5 times a second, the most important part first (these are from the
dry run):

    scissors conf 0.77 DECIDED  | r0.08 p0.11 s0.81 | 322 Hz | index 2.053 V   9% straight | ring 1.222 V  88% bent
    rock     conf 0.85   87 ms  | r0.88 p0.03 s0.09 | 320 Hz | index 1.177 V  93% bent     | ring 1.180 V  92% bent
    paper    conf 0.05 not held | r0.29 p0.37 s0.34 | 317 Hz | index 1.685 V  44% straight | ring 1.650 V  48% straight
    fault    conf 0.00 not held | r0.33 p0.33 s0.33 | 318 Hz | index 1.219 V  89% bent     | ring FAULT 0.02 V < 0.3 V: sensor disconnected?

The shape and its confidence; `DECIDED`, or how long the shape has been held so
far (with confidence ≥ `glove_min_conf`), or `not held` (confidence too low, e.g.
the third line: on the way to rock, still paper by hysteresis; or unknown, or a
fault); the scores; the measured sample rate per finger; each finger's volts,
bend and state (or `FAULT` and why). `--redraw` redraws one line 20 times a
second instead (it can pile up in some terminals, e.g. PowerShell). `--bus N`
picks the I2C bus; `--seconds N` stops after N s.

**The log** (`--log`): one row per sample, written by the sampler thread.

| Column | Meaning |
|---|---|
| `t_ns` | `time.monotonic_ns()` when the sample was complete (A0 is read ~1.5–2.6 ms before A1) |
| `index_v`, `ring_v` | the volts |
| `index_bend`, `ring_bend` | 0 = open hand .. 1 = fist (empty if faulty) |
| `index_state`, `ring_state` | bent / straight (empty if faulty) |
| `shape`, `confidence` | rock, paper, scissors, unknown or fault; 0..1 |
| `p_rock`, `p_paper`, `p_scissors` | the scores, summing to 1 |
| `shape_since_ns` | the first sample of this shape (for lead-time analysis) |
| `held_since_ns` | the first sample of the current hold: this shape with confidence ≥ `glove_min_conf` (empty while not held) |
| `decided_ns` | when it had held long enough (empty until then, and again whenever the hold restarts) |
| `index_fault`, `ring_fault` | why that finger looks broken (empty if fine) |

## What flex.py does, sample by sample

| Step | Rule (settings in `pi/config.py`, "The sensor glove") |
|---|---|
| Fault | below `glove_fault_low_v` (0.3 V) or above `glove_fault_high_v` (3.1 V); an I2C error is a fault on both fingers |
| Bend | (volts − open) / (fist − open), clamped to 0..1 |
| Finger | bent above `glove_bent_above` (0.6), straight below `glove_straight_below` (0.4), unchanged in between |
| Shape | see below |
| Confidence | each finger: 0 at the midpoint (0.5), 1 fully open or closed; the less clear finger counts |
| Scores | the fingers treated as independent: rock = p(index bent) × p(ring bent), and so on; the share of "unknown" is split equally |
| Decided | the same shape, with confidence ≥ `glove_min_conf` (0.3), on every sample for `glove_hold_ms` (25), or `glove_rock_hold_ms` (100) for rock: every throw starts as the pumping fist, as for the camera. If the confidence drops below `glove_min_conf` (a finger near the middle is on its way somewhere), the hold restarts and `decided` goes back to False until the shape has held again |

| Index | Ring | Shape |
|---|---|---|
| straight | straight | paper |
| straight | bent | scissors |
| bent | bent | rock |
| bent | straight | unknown (never decided) |
| any finger faulty | | fault: confidence 0, every score 1/3 (never decided) |

**Known gap: one finger leading the other by a lot.** Going from paper to rock
with the ring finger ahead, the glove passes through scissors (index straight,
ring bent). The confidence check stops that being decided while the fingers
are near the middle, which covers a ring lead of up to ~40 ms. But with a lead
of ~80 ms the ring has finished bending before the index has moved much: for
up to ~54 ms the glove sees a clear, confident scissors, and decides it (in
19 of 20 runs of the fake glove). The same can happen in the game going from
the pumping fist to paper with the index ahead. `tests/test_glove.py` keeps
this as an expected failure until it's fixed. Measure how far real fingers lead
each other first (a `--log` file has both bends on every sample).

From code (from `pi/`):

```python
from glove.ads1115 import ADS1115
from glove.flex import Glove, load_calibration

glove = Glove(ADS1115(bus=1), load_calibration("p01"))
glove.start()          # samples in a background thread
r = glove.latest()     # the newest GloveReading (None before the first); never waits
r.shape, r.confidence, r.scores, r.decided, r.shape_since_ns, r.decided_ns, r.faults
glove.stop()
```

The lock is only held to swap in a finished reading, never while the ADC is
read, so `latest()` returns at once even if the I2C bus hangs.

## Measure on the Pi

Once the glove is wired, measure and note down:

1. **The real sample rate per finger**: the Hz figure in the live view's lines
   (`python tools/glove_live.py live --pid p01`), or from a `--log` file
   (the gaps between `t_ns`). Compare it with the ~190 Hz estimate above.
2. **The CPU % of the sampler thread**: while the live view runs, in another
   terminal: `top -H -p $(pgrep -f glove_live.py)`. `-H` lists each thread; the
   live view's main thread mostly sleeps, so the busy one is the sampler.
3. **Whether the camera's fps drops while the glove thread runs**: run
   `python vision/capture.py` (from `pi/`) alone and note its "Delivered fps",
   then again while `glove_live.py live` runs in another terminal. (Two
   processes show CPU and bus contention; once the glove runs inside
   `main.py`, check again there, since its threads will share one Python.)
4. **If the rate is too low**: the I2C bus can run at 400 kHz instead of
   100 kHz. Add `dtparam=i2c_arm_baudrate=400000` to `/boot/firmware/config.txt`
   and reboot (the ADS1115 and the PCA9685 both support 400 kHz). Then measure
   1–3 again.
