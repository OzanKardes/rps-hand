"""What the OLED on the robot shows (main.py --oled): the game, big enough to read
from 1-2 m.

  - before a count (--start duel/fist): CHALLENGE ME, ACCEPTED, MAKE A FIST
  - on each beat: ROCK, PAPER, SCISSORS, then SHOOT! (READY before beat 1 with the
    metronome)
  - the result, for RESULT_S:  YOU: PAPER / HAND: SCISSORS / HAND WINS
  - between rounds, a small running score at the bottom: HAND 2  DRAW 1  YOU 0

GameScreen takes the same events as the cue line (control/cue.py): main.py hands
the game both (control.cue.combine), so the game itself doesn't change. An event
only notes what happened, so the game loop is never kept waiting: a thread of the
screen's own draws the picture and hands it to the OLED (display/oled.py), whose
own thread sends it. It draws only when the picture changes.

Text is drawn in the biggest bold font that fits, on two lines if that makes it
bigger, and twice as tall if there is room (tall, narrow letters read better from a
distance on a screen this small). The font: DejaVu Sans Bold (on the Pi:
sudo apt install fonts-dejavu-core), else Arial Bold, else Pillow's own.
"""

import functools
import threading

from PIL import Image, ImageDraw, ImageFont

from clock import Clock
from control.cue import CUE_HOLD_S, VERDICTS, WORDS
from display.oled import HEIGHT, WIDTH

RESULT_S = 1.0     # the result shows this long
REFRESH_S = 0.05   # the thread looks this often whether the picture should change
IDLE_TITLE = "RPS-ZERO"  # between rounds when the game shows no state (--start now)
STATUS_WORDS = {"Challenge me": "CHALLENGE ME", "Challenge accepted": "ACCEPTED",
                "Make a fist": "MAKE A FIST"}  # the game's states (state_machine.STATUS)
FONTS = ("DejaVuSans-Bold.ttf", "arialbd.ttf")  # found in the system's font folders
MIN_SIZE, MAX_SIZE = 6, 96


class GameScreen:
    """The game on an display.oled.Oled. start()/stop() run its thread (main.py passes
    it to run() as a part)."""

    def __init__(self, oled, clock=None):
        self.oled, self.clock = oled, clock or Clock()
        self.word_shown = None      # (rows, until): ROCK ... SHOOT!, READY
        self.result_shown = None    # (rows, until): the last result
        self.result_newer = False   # the result came after the word
        self.status_text = None     # the game's state, as shown ("MAKE A FIST"), or None
        self.has_states = False     # the game shows states (--start duel/fist)
        self.score = {"win": 0, "draw": 0, "lose": 0}  # the hand's
        self.shown = None           # the rows on the screen
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stopping = False
        self._thread = None

    # --- The cue's events (control/cue.Cue), from the game loop -------------------

    def status(self, text):
        with self._lock:
            self.status_text = None if text is None else STATUS_WORDS.get(text, text.upper())
            self.has_states = self.has_states or text is not None
        self._wake.set()

    def ready(self, beat_1):
        self._word("READY", until=beat_1)

    def beat(self, n):
        self._word(WORDS[n])

    def shoot(self):
        self._word("SHOOT!")

    def result(self, human, hand, result):
        """As Cue.result: human None if the judge couldn't tell; result the hand's."""
        with self._lock:
            if result in self.score:
                self.score[result] += 1
        self._result(((f"YOU: {(human or '?').upper()}", 16), (f"HAND: {hand.upper()}", 16),
                      (VERDICTS.get(result, "NO RESULT"), 32)))

    def cancelled(self, why):
        self._result((("NO RESULT", HEIGHT),))

    # --- What it shows --------------------------------------------------------------

    def content(self, now=None):
        """The rows on the screen at `now`: ((text, height in pixels), ...), top down."""
        now = self.clock.now() if now is None else now
        with self._lock:
            order = ((self.result_shown, self.word_shown) if self.result_newer
                     else (self.word_shown, self.result_shown))
            for shown in order:  # the newer first, while it lasts
                if shown is not None and now <= shown[1]:
                    return shown[0]
            title = self.status_text or ("" if self.has_states else IDLE_TITLE)
            s = self.score
            return ((title, 50), (f"HAND {s['win']}  DRAW {s['draw']}  YOU {s['lose']}", 14))

    def start(self):
        self._thread = threading.Thread(target=self._run, name="oled screen", daemon=True)
        self._thread.start()

    def stop(self):
        """Stop the thread and switch the screen off."""
        self._stopping = True
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        self.oled.close()

    # --- Inside ---------------------------------------------------------------------

    def _word(self, word, until=None):
        with self._lock:
            self.word_shown = (((word, HEIGHT),),
                               self.clock.now() + CUE_HOLD_S if until is None else until)
            self.result_newer = False
        self._wake.set()

    def _result(self, rows):
        with self._lock:
            self.result_shown = (rows, self.clock.now() + RESULT_S)
            self.result_newer = True
            if self.word_shown is not None and self.word_shown[0][0][0] != "READY":
                self.word_shown = None  # as on the cue line: a result doesn't end the next READY
        self._wake.set()

    def _run(self):
        while not self._stopping:
            self._wake.clear()
            self.refresh()
            self._wake.wait(REFRESH_S)

    def refresh(self):
        """Draw and show the screen if it has changed (the thread calls this)."""
        rows = self.content()
        if rows != self.shown:
            self.oled.show(render(rows))
            self.shown = rows


def render(rows):
    """A 128x64 1-bit picture of rows ((text, height), ...), top down; rows of the same
    height get the same font size."""
    image = Image.new("1", (WIDTH, HEIGHT))
    fits = {text: layout(text, WIDTH, h) for text, h in rows if text}
    smallest = {}
    for text, h in rows:
        if text:
            smallest[h] = min(smallest.get(h, MAX_SIZE), fits[text][0])
    y = 0
    for text, h in rows:
        if text:
            size, lines = fits[text]
            if size > smallest[h]:  # re-fit at the shared size (maybe on other lines)
                size, lines = layout(text, WIDTH, h, smallest[h])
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
