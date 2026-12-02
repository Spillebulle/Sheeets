"""A drawn page under construction, for the tests of what is read from a PDF's
own drawing: staff lines, barlines and characters as `vector.read` hands them
out, and the first engine's boxes and reading of them.  Not a test itself."""

from sheeets import vector

PT = 3.0                          # pixels to a point
SPACE = 14.0
LEFT, TOP, DOWN = 200.0, 300.0, 300.0
WIDE = 300.0                      # the width of a bar
MUSIC, TEXT = "Music", "Text"
HEAD, REST, CLEF = 207, 238, 47


class Page:
    """Heights are of a staff's middle line.  `tokens` is what the first
    engine read, in order; a sign drawn with `read=False` it did not."""

    def __init__(self):
        self.layer = vector.Layer(scale=PT)
        self.boxes = []
        self.tokens = []
        self.staves = 0

    # what is drawn
    def glyph(self, font, code, x, y, size=56.0, wide=16.0):
        self.layer.glyphs.append(vector.Glyph(font, code, x, y, size, x + wide))

    def upright(self, x, y0, y1, width=0.5):
        self.layer.strokes.append(vector.Stroke(x, y0, x, y1, width * PT))

    def staff(self, y, x0, x1, lines=5):
        for k in range(5) if lines == 5 else [2]:
            at = y + (k - 2) * SPACE
            self.layer.strokes.append(vector.Stroke(x0, at, x1, at, 0.4 * PT))

    def head(self, x, y, value="quarter", size=56.0, read=True):
        self.glyph(MUSIC, HEAD, x, y, size)
        self.upright(x + 16, y - 3.2 * SPACE, y, 0.3)
        if read:
            box = [x, y - 7, x + 16, y + 7]
            self.boxes.append((f"note_{value}", box))
            self.token(f"note_{value}", box, "grace" if size < 50 else "none")

    def rest(self, x, y, read=True):
        self.glyph(MUSIC, REST, x, y - SPACE)
        box = [x, y - SPACE - 6, x + 16, y - SPACE + 6]
        self.boxes.append(("rest_whole", box))
        if read:
            self.token("mRest_measure", box)

    def metre(self, x, y, upper, lower, boxed=True):
        for number, at in ((upper, y - SPACE), (lower, y + SPACE)):
            for k, digit in enumerate(str(number)):
                self.glyph(MUSIC, ord(digit), x + 16 * k, at)
        if boxed:
            self.boxes.append((f"meterSig_{upper}_{lower}",
                               [x, y - 2 * SPACE, x + 16 * len(str(lower)), y + 2 * SPACE]))

    def thick(self, x0, x1, y, count):
        self.layer.boxes.append(vector.Box(x0, y - 5, x1, y + 5, True))
        self.over((x0 + x1) / 2, y, count)

    def over(self, middle, y, count):
        for k, digit in enumerate(str(count)):
            self.glyph(MUSIC, ord(digit), middle - 8 * len(str(count)) + 16 * k, y - 3 * SPACE)

    def number(self, y, number):
        for k, digit in enumerate(str(number)):
            self.glyph(TEXT, ord(digit), LEFT + 10 * k, y - 4 * SPACE, 24.0, 10.0)

    # what was read
    def token(self, kind, box, grace="none"):
        self.tokens.append({"cls": {"v": kind, "det": kind}, "real": {"p": 1.0, "det": 1.0},
                            "grace": {"v": grace}, "box": list(box)})

    def bar_read(self, opens):
        self.tokens.append({"cls": {"v": "measure", "det": "measure"}, "real": {"p": 1.0},
                            "clef": {"v": "perc" if opens else None}})

    def barline_read(self, x, y):
        self.token("barLine_single", [x - 2, y - 2 * SPACE, x + 2, y + 2 * SPACE])

    def line(self, row, bars, number=None, first=None, unread=()):
        """A staff of `bars`, each a number of quarter heads, a list of values
        (`"eighth"`; `"~16th"` a small head; `"?16th"` one nothing read),
        "rest", or ("thick", n); `first` a metre at its head; `unread` the
        bars the first engine has nothing of, not even the bar.  Returns its
        middle line's height."""
        y = TOP + row * DOWN
        self.staves += 1
        self.staff(y, LEFT, LEFT + WIDE * len(bars))
        self.glyph(MUSIC, CLEF, LEFT + 4, y)
        self.boxes.append(("clef_percussion", [LEFT + 2, y - 20, LEFT + 22, y + 20]))
        if number:
            self.number(y, number)
        if first:
            self.metre(LEFT + 30, y, *first)
        for k, bar in enumerate(bars):
            x, read = LEFT + WIDE * k, k not in unread
            if read:
                self.bar_read(k == 0)
            self.upright(x + WIDE, y - 2 * SPACE, y + 2 * SPACE)
            if bar == "rest":
                self.rest(x + 150, y, read)
            elif isinstance(bar, tuple):
                self.thick(x + 80, x + 220, y, bar[1])
                if read:
                    self.token("mRest_measure", [x + 80, y - 7, x + 220, y + 7])
            else:
                values = ["quarter"] * bar if isinstance(bar, int) else bar
                for n, value in enumerate(values):
                    self.head(x + 80 + n * 200 / max(len(values), 1), y, value.strip("~?"),
                              36.0 if value[0] == "~" else 56.0, read and value[0] != "?")
            if read:
                self.barline_read(x + WIDE, y)
        return y

    def reading(self):
        return {"tokens": {str(k): token for k, token in enumerate(self.tokens)},
                "staves": self.staves, "systems": self.staves}
