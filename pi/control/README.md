# pi/control/

The game state machine, the decision policies, the hand interface and the
timing log. Servos use Pi 5 hardware PWM on GPIO (PCA9685 board only if timing
proves messy), powered from a separate 5V 3A supply with shared ground.

Files:
- `state_machine.py` – `Game`, the state machine below, and `run()`, the main
  loop with the safety net (whatever happens, the hand ends with `safe_stop()`)
- `decision.py` – when to commit to a move: `HoldPolicy` (default) and
  `FixedOffsetPolicy` (the first design, kept for comparison)
- `hand.py` – the `Hand` interface (abstract base class)
- `fake_hand.py` – `FakeHand`: prints each command with its time, pretends to move
- `real_hand.py` – `RealHand`: the servo hand, **not written yet** (see the spec below)
- `round_log.py` – console lines, and a CSV row + summary per round

## The game

```
          beat 1/2               beat 3 (SHOOT time predicted)
  IDLE ------------> LISTENING -----------------------------> ARMED
   ^  \___________________ beat 3 ________________________/    | poll vision every 5 ms;
   |              LISTENING: no beat for 2 s -> IDLE            | the policy commits -> hand.throw()
   |                                                             v
   |      hold 1 s, then the idle pose                        THROWING
   +--------------------------------------------- RESULT <------+ SHOOT confirmed (and thrown)

  abort from ARMED/THROWING -> idle pose -> IDLE:
     no SHOOT by pred + 400 ms | wrong 4th word | the chant starts again (beat 1-3)
```

The hand pumps on beats 1–3. `pred` is the SHOOT time predicted at beat 3: the
start of the vowel of "shoot" (its "sh" starts ~150 ms earlier). On the laptop
clips SHOOT is confirmed 0–70 ms after `pred`, and beat 3 arrives ~0.5 s before it.

**When to commit (`decision.py`).** The human pumps a fist on every beat and
only forms their throw around SHOOT, so reading vision early just sees the fist.
`HoldPolicy` reads the throw as it forms:
- commit as soon as paper or scissors is seen, usable, on every frame for
  `hold_ms` (25 ms);
- a fist only counts as rock on frames captured after SHOOT is confirmed, and
  needs `rock_hold_ms` (100 ms): every throw starts as a fist, so only the fist
  *staying* closed says it's rock;
- otherwise commit at `pred + deadline_ms` (200) on the latest reading, or the
  random fallback move if that reading is unusable.

The holds are counted in frames at the frame rate the policy measures each
round (the median gap between new frames): 25 ms is 3 frames at 120 fps, 4 at
the camera's 147. So they stay the same in ms if the model runs slower than
the camera.

The hand throws at once, unless that would land it before `pred` (an early
commit waits). All settings are in `pi/config.py`; the defaults are placeholders
until the measurement in `tools/README.md` ("gesture_onset").

**Fallbacks**, each logged with its reason:

| Case | Detected by | What happens |
|---|---|---|
| No reading / stale | `latest()` is None, or older than 100 ms (or from the future) | fallback move at the deadline |
| Low confidence | below 0.6 | fallback move at the deadline |
| "none" | the label is none | fallback move at the deadline |
| SHOOT with no count | SHOOT before beat 3 | ignored; the hand doesn't move |
| Double trigger | a second SHOOT in a round | ignored |
| Wrong 4th word | beat 4, then a reject (not "sh") | abort |
| Chant restarts | beat 1–3 while waiting for SHOOT | abort, and count it as a new round |
| No SHOOT | none by `pred` + 400 ms | abort |
| Ctrl+C / any error | `run()` | `safe_stop()` (a 2nd Ctrl+C can't interrupt it), round logged `interrupted`, error re-raised |

**Later: the hand sets the tempo.** A round starts in one place,
`Game._arm(predicted_shoot)`, and the pump is sent from one place,
`Game._on_beat()`. A tempo-leading mode would schedule pumps at a fixed pace in
`tick()` and call `_arm()` with its own known SHOOT time, behind a config flag.

## Timing log

Each run writes `results/game_<date>.csv` (not committed) and prints a summary
per round. Times are seconds from the start of the run (with `--audio file`,
the same as in the recording); differences are in ms.

| Column | Meaning |
|---|---|
| `outcome` | win / draw / lose / unclear, or no_shoot / wrong_word / chant_restarted / interrupted |
| `predicted_shoot_s` | SHOOT predicted at beat 3 (the vowel) |
| `sh_s`, `vowel_s`, `confirmed_s` | the "sh" of "shoot", its vowel (beat 4), when SHOOT was confirmed |
| `first_readable_s`, `readable_gesture` | the first frame that showed the throw (rock: only after SHOOT) |
| `commit_s`, `commit_how` | when the policy committed, and why |
| `gesture`, `confidence`, `vision_age_ms`, `p_*` | the reading it committed on |
| `vision_fps` | the frame rate the policy got frames at this round (used for the holds) |
| `fallback`, `move` | why the fallback was used (if it was), and the move thrown |
| `throw_s`, `est_finish_s` | `hand.throw()` sent; + `estimated_move_time_s()` |
| `readable_after_vowel_ms` | how late the human's throw became readable |
| `commit_after_readable_ms` | what the policy's hold cost |
| `finish_after_sh_ms`, `finish_after_vowel_ms`, `finish_after_predicted_ms` | **how late the hand lands compared with the human** |
| `human_throw` | what the camera saw 300 ms after the hand finished (the win/lose check, not ground truth) |

## Hand interface spec (for the servo side)

The game drives the hand through seven methods. Implement them in the class
`RealHand` in `pi/control/real_hand.py` (it subclasses `Hand` from
`pi/control/hand.py`; every method is already there as a stub with a TODO).
Nothing else needs changing: `python pi/main.py --hand real` uses it.
`RealHand()` is created with no arguments, so put pins and servo angles at the
top of `real_hand.py`.

### Poses

| Pose | Fingers | Wrist | Elbow |
|---|---|---|---|
| READY | fist | neutral | up |
| REST | open, relaxed | neutral | down |
| rock / paper / scissors | your choice of angles | your choice | down |

### Methods

| Method | When the game calls it | What it must do | Returns |
|---|---|---|---|
| `start()` | once, at startup | set up PWM, power the servos, go to REST | when ready (may block) |
| `ready_pose()` | after `start()` and at the end of each round | go to READY | at once |
| `pump()` | on beats 1, 2 and 3 of the chant | elbow down and back up to READY, one stroke | at once |
| `throw(g)` | when the game commits, around SHOOT | from READY: elbow down while fingers + wrist form `g` (`"rock"`, `"paper"` or `"scissors"`); `ValueError` for anything else | at once |
| `reset()` | end of round, only if `idle_pose = "rest"` | stop what's in progress, go to REST | at once |
| `safe_stop()` | on exit, Ctrl+C or any error | go to REST, wait until still, then stop the PWM (or hold) | only once the hand is still |
| `estimated_move_time_s(g)` | at every throw, to plan the timing | seconds from `throw(g)` until `g` is fully formed, starting from READY | a float, no hardware access |

(With `idle_pose = "rest"` the game also calls `ready_pose()` on beat 1, to
wake the hand up before it pumps.)

### Rules

1. **Commands don't wait.** Every command except `start()` and `safe_stop()`
   starts the motion and returns within 20 ms – no `time.sleep()` in them. The
   game has to keep listening while the hand moves. A two-part motion like
   `pump()` (down, then up) needs a `threading.Timer` or a background thread for
   its second half.
2. **The last command wins.** A new command replaces the one in progress, and
   the hand heads straight for the new target: `throw()` arrives during a pump,
   `ready_pose()` during a throw. Cancel any pending second half (the pump's
   up-stroke) when a new command comes in.
3. **`safe_stop()` is the safety net.** It must never raise (wrap it in
   `try/except`), must work before `start()`, mid-move and when called twice,
   and returns only once the hand is still. Never cut power mid-move.
4. **Measure `estimated_move_time_s(g)`**, e.g. from slow-motion video of
   `throw(g)` from READY to the gesture fully formed. The game uses it to time
   the throw, and the log uses it to report how late the hand lands. Give each
   gesture its own time if they differ.
5. Use `time.monotonic()` for any timing (the same clock as the camera and audio).

### Timing budget

- Beats are ~0.3–0.6 s apart, so `pump()` must finish within one beat.
- `throw(g)` is what matters most. The game commits when it can see the human's
  throw, so the hand lands `estimated_move_time_s(g)` after that. Every ms saved
  here makes the hand look faster than the human; aim for under 200 ms.

### How to check it

On the Pi, from `pi/` with the venv active (**the hand will move**):

    RPS_REAL_HAND=1 python -m unittest tests.test_hand_contract -v

These are the same contract tests `FakeHand` passes. Then try a whole game with a
recording and the fake vision:

    python pi/main.py --hand real --audio file <clip.wav> --vision-mode scripted
