"""What the OLED on the robot shows (main.py --oled): the game, with some attitude,
big enough to read from 1-2 m.

  - waiting (at the start, between rounds, and in the --start duel/fist states):
    an evil grin that squints every FACE_FRAME_S, with the state small underneath
    (CHALLENGE ME, ACCEPTED, MAKE A FIST) or, with --start now, the score
  - the count: ROCK, PAPER, SCISSORS, then SHOOT! (READY before beat 1 with the
    metronome)
  - the hand's throw, big ("PAPER"), once SHOOT! has shown for SHOOT_S
  - the result: a line of banter (BANTER, below: edit away), never the same twice
    in a row, held for the result time, with the score small at the bottom. It
    waits until the hand's throw has shown for GESTURE_S.

GameScreen takes the same events as the cue line (control/cue.py): main.py hands
the game both (control.cue.combine), so the game itself doesn't change. An event
only notes what happened, so the game loop is never kept waiting: a thread of the
screen's own draws the picture and hands it to the OLED (display/oled.py), whose
own thread sends it. It draws only when the picture changes.

Everything is 1-bit, drawn straight (no dithering). Text is centred, in the biggest
DejaVu Sans Bold that fits, on two lines if that makes it bigger, and twice as tall
if there is room (tall, narrow letters read better from a distance on a screen this
small). On the Pi: sudo apt install fonts-dejavu-core (else Arial Bold, else
Pillow's own small font). The face is Pillow shapes only.
"""

import functools
import random
import threading
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from clock import Clock
from control.cue import CUE_HOLD_S, WORDS
from display.oled import HEIGHT, WIDTH

# The result's line, picked at random from the outcome's list, never the same line
# twice in a row. Edit freely (capitals read best).
BANTER = {
    "win": ["LOLLL", "TOO SLOW", "EZ", "READ YOU", "CALLED IT", "SKILL ISSUE",  # hand wins
            "GG NO RE", "PREDICTABLE"],
    "draw": ["AGAIN.", "LUCKY", "HMM..."],
    "lose": ["...REMATCH", "GLITCH", "NOT FAIR"],  # the human wins
    "unclear": ["NO RESULT"],  # the judge couldn't tell, or the round ended without one
}

RESULT_S = 1.0       # the result shows this long (main.py: the game's result_hold_ms)
SHOOT_S = 0.25       # SHOOT! shows at least this long before the hand's throw
GESTURE_S = 0.4      # the hand's throw shows at least this long before the result
FACE_FRAME_S = 0.8   # the face grins, squints, grins... this long each
REFRESH_S = 0.05     # the thread looks this often whether the picture should change
FACE_H = 48          # the face's rows; the text under it gets the rest
STATUS_WORDS = {"Challenge me": "CHALLENGE ME", "Challenge accepted": "ACCEPTED",
                "Make a fist": "MAKE A FIST"}  # the game's states (state_machine.STATUS)
FONTS = ("DejaVuSans-Bold.ttf", "arialbd.ttf")  # found in the system's font folders
MIN_SIZE, MAX_SIZE = 6, 96


@dataclass(frozen=True)
class Face:
    """A row of the screen that is the face: frame 0 grins, 1 squints."""
    frame: int


def face_frame(now):
    """Which face frame is up at `now`: 0, 1, 0, 1... FACE_FRAME_S each."""
    return int(now / FACE_FRAME_S) % 2


READY_ROWS = (("READY", HEIGHT),)


class GameScreen:
    """The game on an display.oled.Oled. start()/stop() run its thread (main.py passes
    it to run() as a part). rng picks the banter (a random.Random)."""

    def __init__(self, oled, clock=None, result_s=RESULT_S, rng=None):
        self.oled, self.clock = oled, clock or Clock()
        self.result_s = result_s
        self.rng = rng or random.Random()
        self.items = []             # (start, until, rows): the latest started shows
        self.shoot_at = None        # this round: when SHOOT! showed,
        self.move = None            # the hand's throw,
        self.gesture_at = None      # and when that shows
        self.status_text = None     # the game's state, as shown ("MAKE A FIST"), or None
        self.score = {"win": 0, "draw": 0, "lose": 0}  # the hand's
        self.last_line = None       # the last banter line
        self.notice_text = None     # over everything until cleared: "BOOTING", "NO GLOVE"
        self.shown = None           # the rows on the screen
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stopping = False
        self._thread = None

    # --- The cue's events (control/cue.Cue), from the game loop -------------------

    def status(self, text):
        with self._lock:
            self.status_text = None if text is None else STATUS_WORDS.get(text, text.upper())
        self._wake.set()

    def ready(self, beat_1):
        with self._lock:
            self._new_round()
            self._add(self.clock.now(), beat_1, READY_ROWS)
        self._wake.set()

    def beat(self, n):
        now = self.clock.now()
        with self._lock:
            if n == 1:
                self._new_round()
            self._add(now, now + CUE_HOLD_S, ((WORDS[n], HEIGHT),))
        self._wake.set()

    def shoot(self):
        now = self.clock.now()
        with self._lock:
            self.shoot_at = now
            self._add(now, now + CUE_HOLD_S, (("SHOOT!", HEIGHT),))
            if self.move is not None:  # already sent: it shows after SHOOT!
                self._gesture(now)
        self._wake.set()

    def thrown(self, move):
        """The hand was sent its throw (again, after a revision): show it, big, once
        SHOOT! has shown for SHOOT_S (not before SHOOT!: no spoilers)."""
        with self._lock:
            self.move = move
            if self.shoot_at is not None:
                self._gesture(self.clock.now())
        self._wake.set()

    def result(self, human, hand, result):
        """As Cue.result: result is the hand's (win, lose, draw or unclear)."""
        with self._lock:
            if result in self.score:
                self.score[result] += 1
            self._result(BANTER.get(result, BANTER["unclear"]), wait_for_gesture=True)
        self._wake.set()

    def cancelled(self, why):
        with self._lock:
            self._result(BANTER["unclear"], wait_for_gesture=False)
        self._wake.set()

    def notice(self, text):
        """Show text big over everything ("BOOTING", "NO GLOVE", "NO HAND": main.py
        while it finds its parts) until notice(None)."""
        with self._lock:
            self.notice_text = text
        self._wake.set()

    # --- What it shows --------------------------------------------------------------

    def content(self, now=None):
        """The rows on the screen at `now`: ((text or Face, height in pixels), ...)."""
        now = self.clock.now() if now is None else now
        with self._lock:
            if self.notice_text:
                return ((self.notice_text, HEIGHT),)
            latest = None
            for start, until, rows in self.items:  # the latest started, while it lasts
                if start <= now <= until and (latest is None or start >= latest[0]):
                    latest = (start, rows)
            if latest is not None:
                return latest[1]
            return ((Face(face_frame(now)), FACE_H),
                    (self.status_text or self._score(), HEIGHT - FACE_H))

    def start(self):
        """Start the thread (once: main.py starts it early, run() again)."""
        if self._thread is None and not self._stopping:
            self._thread = threading.Thread(target=self._run, name="oled screen", daemon=True)
            self._thread.start()

    def stop(self):
        """Stop the thread and switch the screen off (once)."""
        if self._stopping:
            return
        self._stopping = True
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        self.oled.close()

    def refresh(self):
        """Draw and show the screen if it has changed (the thread calls this)."""
        rows = self.content()
        if rows != self.shown:
            self.oled.show(render(rows))
            self.shown = rows

    # --- Inside (call with the lock held) ---------------------------------------------

    def _add(self, start, until, rows):
        now = self.clock.now()
        self.items = [item for item in self.items if item[1] >= now] + [(start, until, rows)]

    def _new_round(self):
        """A count starts: forget the last round's throw, and anything still to come."""
        now = self.clock.now()
        self.items = [item for item in self.items if item[0] <= now]
        self.shoot_at = self.move = self.gesture_at = None

    def _gesture(self, now):
        self.gesture_at = max(now, self.shoot_at + SHOOT_S)
        self._add(self.gesture_at, self.gesture_at + 3.0, ((self.move.upper(), HEIGHT),))

    def _result(self, lines, wait_for_gesture):
        """A line from lines (not the last one shown), held for result_s, with the
        score; after the hand's throw has shown for GESTURE_S, if it has."""
        line = self.rng.choice([one for one in lines if one != self.last_line] or lines)
        self.last_line = line
        start = self.clock.now()
        if wait_for_gesture and self.gesture_at is not None:
            start = max(start, self.gesture_at + GESTURE_S)
        # what shows until then ends there (but READY, as on the cue line: a late result
        # doesn't end the next round's READY), and anything still to come is dropped
        self.items = [(s, u if rows == READY_ROWS else min(u, start), rows)
                      for s, u, rows in self.items if s <= start]
        self._add(start, start + self.result_s, ((line, FACE_H), (self._score(), HEIGHT - FACE_H)))
        self.shoot_at = self.move = self.gesture_at = None

    def _score(self):
        s = self.score
        return f"HAND {s['win']}  DRAW {s['draw']}  YOU {s['lose']}"

    def _run(self):
        while not self._stopping:
            self._wake.clear()
            self.refresh()
            self._wake.wait(REFRESH_S)


def face(frame, w=WIDTH, h=FACE_H):
    """The evil grin as a w x h 1-bit picture, Pillow shapes only: angry brows slanting
    down to the middle, narrowed eyes, a wide grin full of teeth. frame 1 squints:
    the eyes become slits and the brows come down."""
    image = Image.new("1", (w, h))
    draw = ImageDraw.Draw(image)
    mid = w / 2
    # the grin first (the bite out of its top would wipe the eyes): the lower half of a
    # wide ellipse with its top bitten out in the middle, so the corners curl up; then
    # the gaps between the teeth, and between the two rows of them
    draw.chord((6, 6, w - 7, h - 1), 0, 180, fill=255)
    draw.ellipse((24, 6, w - 25, 32), fill=0)
    for x in range(int(mid) - 36, int(mid) + 37, 12):
        draw.line((x, 30, x, h - 1), fill=0, width=2)
    draw.line((10, 39, w - 11, 39), fill=0, width=2)
    down = 2 if frame else 0  # the brows come down when it squints
    for side in (-1, 1):  # the left half, then the right, mirrored about the middle

        def at(x, y):  # x counted out from the middle
            return (mid + side * x, y)

        draw.polygon([at(8, 13 + down), at(47, 1 + down), at(49, 6 + down),
                      at(10, 18 + down)], fill=255)  # brow: low at the middle, high outside
        if frame:
            draw.polygon([at(11, 24), at(42, 18), at(44, 20), at(32, 26), at(15, 27)],
                         fill=255)  # a slit, curved underneath
        else:
            draw.polygon([at(11, 21), at(43, 12), at(44, 17), at(40, 23), at(30, 28),
                          at(18, 28)], fill=255)  # the eye, its lid slanting like the brow
            px = mid + side * 24
            draw.ellipse((px - 3, 19, px + 3, 25), fill=0)  # the pupil, looking at you
    return image


def render(rows):
    """A 128x64 1-bit picture of rows ((text or Face, height), ...), top down; text
    rows of the same height get the same font size."""
    image = Image.new("1", (WIDTH, HEIGHT))
    texts = [(item, h) for item, h in rows if isinstance(item, str) and item]
    fits = {text: layout(text, WIDTH, h) for text, h in texts}
    smallest = {}
    for text, h in texts:
        smallest[h] = min(smallest.get(h, MAX_SIZE), fits[text][0])
    y = 0
    for item, h in rows:
        if isinstance(item, Face):
            image.paste(face(item.frame, WIDTH, h), (0, y))
        elif item:
            size, lines = fits[item]
            if size > smallest[h]:  # re-fit at the shared size (maybe on other lines)
                size, lines = layout(item, WIDTH, h, smallest[h])
            block = text_block(lines, size)
            if block.height * 2 <= h:  # room to make it twice as tall
                block = block.resize((block.width, block.height * 2), Image.NEAREST)
            image.paste(block, ((WIDTH - block.width) // 2, y + (h - block.height) // 2))
        y += h
    return image


@functools.lru_cache(maxsize=256)
def layout(text, w, h, max_size=MAX_SIZE):
    """(size, lines): the biggest font size up to max_size, and the lines (one, or two
    split at a space), that fit text in a w x h box."""
    words = text.split()
    options = [(text,)] + [(" ".join(words[:i]), " ".join(words[i:]))
                           for i in range(1, len(words))]
    best = (0, (text,))
    for lines in options:
        lo, hi, size = MIN_SIZE, max_size, 0
        while lo <= hi:  # the biggest size that fits (width and height grow with it)
            mid = (lo + hi) // 2
            bw, bh = block_size(lines, mid)
            if bw <= w and bh <= h:
                size, lo = mid, mid + 1
            else:
                hi = mid - 1
        if size > best[0]:
            best = (size, lines)
    return best if best[0] else (MIN_SIZE, (text,))  # too long for any size: cut off


def block_size(lines, size):
    """(width, height) of the lines drawn at this size: capital height each, a gap
    of a quarter of that between them."""
    f = font(size)
    top, bottom = cap(f)
    line_h = bottom - top
    widths = [f.getbbox(line)[2] - f.getbbox(line)[0] for line in lines]
    return max(widths), len(lines) * line_h + (len(lines) - 1) * gap(line_h)


def text_block(lines, size):
    """The lines drawn at this size, each centred, on an image just big enough."""
    f = font(size)
    top, bottom = cap(f)
    line_h = bottom - top
    w, h = block_size(lines, size)
    image = Image.new("1", (max(w, 1), max(h, 1)))
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        x0, _, x1, _ = f.getbbox(line)
        draw.text(((w - (x1 - x0)) // 2 - x0, i * (line_h + gap(line_h)) - top), line,
                  font=f, fill=255)
    return image


def gap(line_h):
    return max(2, line_h // 4)


def cap(f):
    """The top and bottom of a capital letter in this font (the text is all capitals)."""
    _, top, _, bottom = f.getbbox("H")
    return top, bottom


@functools.lru_cache(maxsize=None)
def font(size):
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except (OSError, ImportError):  # not there, or Pillow without FreeType
            pass
    try:
        return ImageFont.load_default(size)  # Pillow 10.1+: a font that scales
    except TypeError:
        return ImageFont.load_default()      # older: one small size only
