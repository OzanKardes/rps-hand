# Decisions

Design decision log. Copy the template below for each new decision.

---

## Decision 1: Bela vs Pi

Options: Bela only, Bela + Pi hybrid, Pi 5 only.

Reasons for Pi-only:
one computer, codebase and power supply, so fewer failure points on demo day;
the camera and model need the Pi’s CPU anyway;
it’s easier to justify under Resourcefulness than two computers.
Trade-offs:
Linux timing jitter of a few ms, which you’ll measure;
thinner staff support, since Bela is the supported platform;
servo PWM done on the Pi.

Evidence: the handbook allows other embedded platforms (“your choice of platform will not affect your grade”). Add your fps and latency measurements once you have them.

---

## Decision 2: PS3 Eye camera settings on the Pi

### Context

PS3 Eye settings tested on the Raspberry Pi 5.

### Options considered

- Requesting 187 fps vs 125 fps at 320x240.

### Evidence

- Device `/dev/video0`, 320x240, YUYV.
- Requesting 187 fps measured ~147 fps; requesting 125 fps measured ~98 fps.

### Decision

- Format: `/dev/video0`, 320x240, YUYV.
- Manual exposure: `auto_exposure=1`, `gain_automatic=0`, `exposure=30`,
  `gain=20`, `power_line_frequency=1` (50 Hz).
- Apply these with `v4l2-ctl` AFTER OpenCV opens the camera, as opening it can
  reset them.
- Next bottleneck to measure is model inference fps, not the camera.

### Date

2026-11-05

---

## Decision N: <title>

### Context

### Options considered

### Evidence

### Decision

### Date
