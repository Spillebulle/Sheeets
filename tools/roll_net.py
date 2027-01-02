"""Teach `src/sheeets/roll_net.npz`: how many roll strokes a note has.

    python tools/roll_net.py glyphs GLYPHS.npz              the music fonts Verovio ships, as pictures
    python tools/roll_net.py draw GLYPHS.npz OUT.npz 300000 [workers]
    python tools/roll_net.py teach OUT.npz src/sheeets/roll_net.npz
    python tools/roll_net.py look OUT.npz SHEET.png         what it is taught from

Every picture it learns from is drawn here: a head in the middle of the window
(`sheeets.roll_net.window`) with its stem, flags or beams, none to three
strokes or a z on it, and round it what stands round a note: the other voice
with strokes of its own, neighbours, ledger lines, ties, accents, dynamics,
barlines, trills, dirt.  Nothing of a real piece goes in: pieces are copyright,
and the real ones are what it is tested on (`NOTES.md`, "A reader for rolls").

`draw` and `teach` need numpy, scipy, Pillow and PyTorch, and nothing else of
Sheeets; the reader itself needs numpy only.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np

W, H, UNIT = 64, 112, 12.0                  # as `sheeets.roll_net`
K = 3                                       # drawn this much larger
U = UNIT * K                                # a staff space as drawn
BUZZ = 4                                    # the class of a z
FONTS = ("Bravura", "Gootville", "Leipzig", "Leland", "Petaluma")
SIGNS = {
    "whole": "E0A2", "half": "E0A3", "black": "E0A4", "x": "E0A9", "ring": "E0B3", "xhalf": "E0A8", "xwhole": "E0A7",
    "dwhole": "E0D8", "dhalf": "E0D9", "dblack": "E0DB",
    "flag1u": "E240", "flag1d": "E241", "flag2u": "E242", "flag2d": "E243", "flag3u": "E244", "flag3d": "E245",
    "rest1": "E4E3", "rest2": "E4E4", "rest4": "E4E5", "rest8": "E4E6", "rest16": "E4E7",
    "flat": "E260", "natural": "E261", "sharp": "E262", "perc": "E069", "bass": "E062", "treble": "E050",
    "accent": "E4A0", "accentb": "E4A1", "marc": "E4AC", "fermata": "E4C0", "fermatab": "E4C1",
    "p": "E520", "f": "E522", "ff": "E52F", "mf": "E52D", "mp": "E52C", "pp": "E52B", "sfz": "E539", "fp": "E534",
    "trill": "E566", "wave": "EAA4", "two": "E082", "three": "E083", "four": "E084", "six": "E086", "eight": "E088",
}


def glyphs(out: Path) -> None:
    """font/sign -> its ink, 250 pixels to four spaces' height."""
    import pymupdf
    import verovio

    data = Path(verovio.__file__).parent / "data"
    kept = {}
    for font in FONTS:
        for name, code in SIGNS.items():
            file = data / font / f"{code}.xml"
            if not file.exists():
                continue
            svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="-400 -2400 4000 4000">'
                   '<rect x="-400" y="-2400" width="4000" height="4000" fill="white"/>'
                   + file.read_text(encoding="utf-8") + "</svg>").replace("<symbol", "<g").replace("</symbol>", "</g>")
            pix = pymupdf.open(stream=svg.encode(), filetype="svg")[0].get_pixmap(
                matrix=pymupdf.Matrix(.5, .5), colorspace=pymupdf.csGRAY)
            ink = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width] < 128
            ys, xs = np.nonzero(ink.any(axis=1))[0], np.nonzero(ink.any(axis=0))[0]
            if len(ys):
                kept[f"{font}/{name}"] = ink[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
                kept[f"{font}/{name}/size"] = np.array([4000 / pix.height / 250])      # spaces to a pixel
    np.savez_compressed(out, **kept)
    print(len(kept) // 2, "signs")


_CACHE: dict = {}


class Page:
    """A window being drawn, in staff spaces from its middle."""

    def __init__(self, signs: dict, hand: bool):
        from PIL import Image, ImageDraw

        self.signs, self.hand = signs, hand
        self.font = random.choice(FONTS)
        self.image = Image.new("L", (W * K, H * K))
        self.pen = ImageDraw.Draw(self.image)
        self.wobble = random.uniform(.02, .07) if hand else 0.0

    def at(self, x: float, y: float) -> tuple[float, float]:
        if self.wobble:
            x, y = x + random.gauss(0, self.wobble), y + random.gauss(0, self.wobble)
        return W * K / 2 + x * U, H * K / 2 + y * U

    def line(self, x0: float, y0: float, x1: float, y1: float, thick: float, tone: int = 255) -> None:
        self.pen.line([self.at(x0, y0), self.at(x1, y1)], fill=tone, width=max(1, round(thick * U)))

    def slab(self, x0: float, y0: float, x1: float, y1: float, thick: float) -> None:
        """A beam or a stroke: upright ends, `thick` measured upright."""
        a, b = self.at(x0, y0), self.at(x1, y1)
        t = thick * U / 2
        self.pen.polygon([(a[0], a[1] - t), (b[0], b[1] - t), (b[0], b[1] + t), (a[0], a[1] + t)], fill=255)

    def curve(self, x0: float, y0: float, x1: float, y1: float, bow: float, thick: float) -> None:
        points = []
        for k in range(13):
            t = k / 12
            points.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t + bow * 4 * t * (1 - t)))
        for k, ((a, b), (c, d)) in enumerate(zip(points, points[1:])):
            self.pen.line([(W * K / 2 + a * U, H * K / 2 + b * U), (W * K / 2 + c * U, H * K / 2 + d * U)], fill=255,
                          width=max(1, round(thick * U * (.5 + .5 * np.sin(np.pi * (k + .5) / 12)))))

    def sign(self, name: str, x: float, y: float, scale: float = 1.0, where: str = "cc", turn: float = 0.0) -> float:
        """A sign of the font with its middle (c), left, right, top or bottom at x, y; its width in spaces."""
        from PIL import Image

        key = f"{self.font}/{name}"
        if key not in self.signs:
            key = f"Bravura/{name}"
            if key not in self.signs:
                return 0.0
        ink, size = self.signs[key], float(self.signs[key + "/size"][0]) * scale
        wide, tall = max(1, round(ink.shape[1] * size * U)), max(1, round(ink.shape[0] * size * U))
        cached = (key, wide, tall)
        if cached not in _CACHE:
            if len(_CACHE) > 3000:
                _CACHE.clear()
            _CACHE[cached] = Image.fromarray((ink * 255).astype(np.uint8)).resize((wide, tall), Image.BILINEAR)
        mask = _CACHE[cached]
        if turn or self.hand:
            mask = mask.rotate(turn + random.gauss(0, 4 if self.hand else 0), expand=True, resample=Image.BILINEAR)
        cx, cy = self.at(x, y)
        left = cx - (0 if where[0] == "l" else mask.width if where[0] == "r" else mask.width / 2)
        top = cy - (0 if where[1] == "t" else mask.height if where[1] == "b" else mask.height / 2)
        self.image.paste(255, (round(left), round(top)), mask)
        return mask.width / U


def _strokes(page: Page, x: float, y: float, way: int, count: int, look: dict) -> float:
    """`count` strokes (or a z) from `y` on, going up (-1) or down (1); where the last one is."""
    if count == BUZZ:
        w, h, t = look["zw"] / 2, look["zh"] / 2, look["zt"]
        y += way * h
        for a, b, c, d in ((-w, -h, w, -h), (w, -h, -w, h), (-w, h, w, h)):
            page.line(x + a, y + b, x + c, y + d, t if b == d else t * look["zd"])
        return y + way * h
    for k in range(count):
        at = y + way * k * look["step"] + (random.gauss(0, .05) if page.hand else 0)
        half = look["wide"] / 2 * (random.uniform(.8, 1.2) if page.hand else 1)
        rise = look["rise"] * half + (random.gauss(0, .06) if page.hand else 0)
        off = look["off"]
        page.slab(x - half + off, at + rise, x + half + off, at - rise, look["thick"])
        y_last = at
    return y_last if count else y


def _look(hand: bool) -> dict:
    """One publisher's way of drawing strokes."""
    thick = random.uniform(.14, .55)
    return {"thick": thick, "wide": random.uniform(.75, 1.7), "rise": random.choice((random.uniform(.15, .75), random.uniform(.3, .55))),
            "step": thick + random.uniform(.16, .5) if thick > .3 else thick + random.uniform(.25, .7),
            "off": random.gauss(0, .12 if hand else .03), "zw": random.uniform(.55, 1.2), "zh": random.uniform(.55, 1.2),
            "zt": random.uniform(.1, .25), "zd": random.uniform(.5, 1.6)}


def _note(page: Page, x: float, y: float, value: str, stem: int, count: int, look: dict, chord: bool = False,
          reach: float | None = None, kind: str | None = None) -> None:
    """A note with its head at x, y: value w h q e s t, stem -1 up, 1 down, 0 none."""
    r = random.random
    scale = look["head"]
    names = {"w": ("whole", "xwhole", "dwhole", "ring"), "h": ("half", "xhalf", "dhalf", "ring")}.get(
        value, ("black", "x", "dblack", "ring"))
    name = kind or (names[0] if r() < .78 else random.choice(names[1:]))
    wide = page.sign(name, x, y, scale) or 1.2
    far = y
    if chord:
        others = random.sample([-7, -6, -5, -4, -3, -2, 2, 3, 4, 5, 6, 7], random.choice((1, 1, 2)))
        for step in others:
            if r() < .12 and abs(step) == 2:
                step //= 2
            at = y + step / 2
            page.sign(names[0], x + (wide * .9 if abs(step) == 1 else 0), at, scale)
            if stem and (at - far) * stem > 0:
                far = at
            elif not stem and count and (at - far) * look["side"] > 0:
                far = at
    if value == "w" or not stem:
        if count:
            side = look["side"]
            _strokes(page, x + random.gauss(0, .06), far + side * (.5 + look["gap"] + (look["zh"] / 2 if False else .15)), side, count, look)
        return
    length = reach or look["stem"] + (.35 * count if count in (1, 2, 3) and r() < .6 else 0)
    at = x - stem * (wide / 2 - look["pen"] / 2)
    if name == "x" and r() < .3:
        at = x
    end = far + stem * length
    lean = random.gauss(0, .08) if page.hand else 0
    if r() < .06:                                       # a worn stem
        cut = random.uniform(.2, .8)
        page.line(at, y, at + lean * cut, y + (end - y) * cut, look["pen"])
        page.line(at + lean * (cut + .06), y + (end - y) * (cut + .06), at + lean, end, look["pen"])
    else:
        page.line(at, y, at + lean, end, look["pen"])
    flags = {"e": 1, "s": 2, "t": 3}.get(value, 0)
    if flags:
        if look["beamed"]:
            left, right = random.choice(((-3.2, 0), (0, 3.2), (-3.2, 3.2)))
            slope = look["slope"]
            for k in range(flags):
                b = end - stem * (k * look["beamstep"] + look["beam"] / 2)
                short = k and r() < .3
                l, q = (max(left, -1.1), min(right, 1.1)) if short else (left, right)
                page.slab(at + l, b + slope * l, at + q, b + slope * q, look["beam"])
        else:
            page.sign(f"flag{flags}{'u' if stem < 0 else 'd'}", at - look["pen"] / 2, end, scale, "l" + ("t" if stem < 0 else "b"))
    if count:
        tail = (flags * look["beamstep"] if look["beamed"] else min(1.6, .9 + .5 * flags) * (1 if stem < 0 else 1)) if flags else 0
        room = abs(end - far) - .5 - tail
        size = look["zh"] if count == BUZZ else (count - 1) * look["step"]
        start = .5 + max(.25, min(look["gap"], room - size - .1) if r() < .8 else (room - size) / 2 + look["thick"] / 2)
        _strokes(page, at + lean / 2, far + stem * start, stem, count, look)


def one(signs: dict) -> tuple[np.ndarray, int]:
    """(picture, strokes of the note in its middle: 0 to 3, or BUZZ)."""
    from scipy import ndimage

    r, u = random.random, random.uniform
    hand = r() < .3
    page = Page(signs, hand)
    look = _look(hand)
    look.update(head=u(.85, 1.2), stem=u(2.3, 4.6) if r() < .8 else u(1.8, 6), pen=u(.06, .2), beamed=r() < .6, slope=u(-.28, .28),
                beam=u(.3, .6), beamstep=0, gap=u(.25, 1.5), side=random.choice((-1, 1)))
    look["beamstep"] = look["beam"] + u(.15, .35)
    # the staff: the head on one of its places
    place = random.choice((random.randint(-4, 4), random.randint(-4, 4), random.randint(-8, 8)))      # half spaces over the middle line
    middle = place / 2
    lines = [middle + k for k in (-2, -1, 0, 1, 2)] if r() < .96 else [middle]
    rule, lean = u(.05, .2), u(-.02, .02)
    if r() < .97:
        for y in lines:
            page.line(-3, y - 3 * lean, 3, y + 3 * lean, rule)
    value = random.choice("wwwhhhhqqqess") if r() < .97 else "t"
    count = random.choices((0, 1, 2, 3, BUZZ), (46, 7, 13, 27, 7))[0]
    if value == "t" or value == "s" and count == BUZZ:
        count = 0
    stem = 0 if value == "w" else random.choice((-1, 1))
    for y, k in ((lines[0], -1), (lines[-1], 1)):       # ledger lines
        at = y + k
        while (at - (0 + k * .1)) * k <= 0:
            page.line(-.95, at, .95, at, rule * u(.9, 1.6))
            at += k
    _note(page, 0, 0, value, stem, count, look, r() < .22)
    # the other voice, on the same beat: its strokes are not this note's
    if r() < .3:
        way = -stem if stem else -look["side"] if count else random.choice((-1, 1))
        apart = random.randint(2, 9) / 2
        other = random.choice("whhqqes")
        theirs = random.choice((0, 0, 1, 2, 3, 3, BUZZ)) if other != "w" else 0
        if not (value == "w" and other == "w"):
            _note(page, random.choice((0, 0, 0, random.choice((-1.2, 1.2)))), way * apart, other, way if other != "w" else 0, theirs, look)
    # neighbours
    for side in (-1, 1):
        way = r()
        x = side * u(1.9, 3.3)
        if way < .3:
            other = random.choice("hqqess")
            _note(page, x, random.randint(-6, 6) / 2, other, stem or random.choice((-1, 1)),
                  random.choice((0, 0, count, random.choice((1, 2, 3)))), look)
        elif way < .38:
            page.line(side * u(1.3, 2.6), lines[0], side * u(1.3, 2.6), lines[-1], rule * u(1, 4))
        elif way < .5:
            page.sign(random.choice(("rest2", "rest4", "rest8", "rest16", "rest1")), x, middle + random.choice((0, 0, -2, 2)))
        elif way < .6 and side < 0:
            page.sign(random.choice(("flat", "natural", "sharp")), -u(1.15, 1.7), 0)
        elif way < .7 and side > 0:
            s = u(.18, .32)
            cx, cy = page.at(u(1, 1.5), -.5 if place % 2 == 0 else 0)
            page.pen.ellipse([cx - s * U, cy - s * U, cx + s * U, cy + s * U], fill=255)
        elif way < .74:
            page.sign(random.choice(("perc", "bass", "treble", "three", "two", "four", "six")), x, middle)
    # over and under it
    if r() < .35:                                       # a tie or a slur
        way = random.choice((-1, 1))
        y = way * u(.5, 1.1)
        side = random.choice((-1, 1))
        page.curve(side * u(0, .8), y, side * 3.4, y + u(-.3, .3), way * u(.2, 1.1), u(.08, .22))
        if r() < .4:
            page.curve(-side * u(0, .8), y, -side * 3.4, y, way * u(.2, 1.1), u(.08, .22))
    if r() < .3:
        way = random.choice((-1, 1)) if count == 0 else (-stem or -look["side"]) if r() < .85 else (stem or look["side"])
        busy = count and way == (stem or look["side"])
        y = way * (u(4.4, 5) if busy or stem == way else u(.95, 2))
        page.sign(random.choice(("accent", "accent", "marc", "fermata" if way < 0 else "fermatab", "accentb")), u(-.1, .1), y, u(.8, 1.2))
    if r() < .12:
        page.pen.ellipse([c + d for c, d in zip(page.at(0, (-stem or 1) * u(.8, 1.2)) * 2, (-4, -4, 4, 4))], fill=255)
    if r() < .35:                                       # dynamics, a word's letters
        way = 1 if r() < .7 else -1
        y = way * u(2.6, 4.6)
        if not (count and way == (stem or look["side"])) or abs(y) > 4.2:
            page.sign(random.choice(("p", "f", "ff", "mf", "mp", "pp", "sfz", "fp")), u(-1.6, 1.6), y, u(.8, 1.1))
    if r() < .08 and not (count and (stem or look["side"]) < 0):
        y = -u(1.6, 4.4)                                # a trill's line
        x = -3.2
        while x < 3.2:
            x += max(.3, page.sign("wave", x, y, 1.0, "lc"))
    if r() < .1:                                        # a hairpin, a bracket
        y, open_ = u(2.5, 4.5) * random.choice((1, 1, -1)), u(.2, .8)
        if not (count and (stem or look["side"]) * y > 0):
            page.line(-3, y - open_, 3, y - open_ * u(0, 1), .1)
            page.line(-3, y + open_, 3, y + open_ * u(0, 1), .1)
    if r() < .05 and not count:                         # no note at all: a number, a rest
        page.pen.rectangle([0, 0, W * K, H * K], fill=0)
        for y in lines:
            page.line(-3, y, 3, y, rule)
        page.sign(random.choice(("two", "three", "four", "six", "eight", "rest2", "rest1", "rest4")), 0, u(-.5, .5), u(.9, 1.4))
        if r() < .5:
            page.slab(-3, middle, 3, middle, u(.5, 1))
    ink = np.asarray(page.image, dtype=np.float32) / 255
    fat = r()
    if fat < .14:
        ink = ndimage.grey_dilation(ink, size=random.choice((3, 3, 5, 7)))
    elif fat < .2:
        ink = ndimage.grey_erosion(ink, size=(3, 3))
    if r() < .7:                                        # ink that runs, paper that is rough
        rough = ndimage.zoom(np.random.normal(0, 1, (H * K // 6 + 1, W * K // 6 + 1)), 6, order=1)[:H * K, :W * K]
        ink = ndimage.gaussian_filter(ink, u(.8, 3)) + rough * u(0, .14)
        if r() < .6:
            ink = np.clip((ink - u(.3, .62)) * u(3, 14) + .5, 0, 1)
    turn = random.gauss(0, 1.2)
    if abs(turn) > .3:
        ink = ndimage.rotate(ink, turn, reshape=False, order=1, mode="nearest")
    for _ in range(random.choice((0, 0, 0, 0, 1, 4, 15))):
        y, x, s = random.randrange(H * K), random.randrange(W * K), random.choice((1, 2, 3, 5))
        ink[y:y + s, x:x + s] = r()
    ink = ndimage.gaussian_filter(ink, u(.5, 2.8))
    small = ink.reshape(H, K, W, K).mean(axis=(1, 3))
    return (255 - np.clip(small * 255, 0, 255)).astype(np.uint8), count


def _many(job: tuple) -> tuple[np.ndarray, np.ndarray]:
    file, number, seed = job
    random.seed(seed)
    np.random.seed(seed)
    with np.load(file) as kept:
        signs = {name: kept[name] for name in kept.files}
    pairs = [one(signs) for _ in range(number)]
    return np.stack([p[0] for p in pairs]), np.array([p[1] for p in pairs], dtype=np.uint8)


def draw(signs: Path, out: Path, number: int, workers: int = 3) -> None:
    from concurrent.futures import ProcessPoolExecutor

    jobs = [(str(signs), min(1000, number), seed) for seed in range(max(1, number // 1000))]
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(_many, jobs))
    np.savez(out, x=np.concatenate([d[0] for d in done]), y=np.concatenate([d[1] for d in done]))
    print("drawn", sum(len(d[1]) for d in done), flush=True)


def look(drawn: Path, out: Path) -> None:
    from PIL import Image, ImageDraw

    data = np.load(drawn)
    sheet = Image.new("L", (24 * (W + 2), 10 * (H + 2)), 255)
    for k, (x, y) in enumerate(zip(data["x"][:240], data["y"][:240])):
        at = (k % 24 * (W + 2), k // 24 * (H + 2))
        sheet.paste(Image.fromarray(x), at)
        ImageDraw.Draw(sheet).text((at[0] + 2, at[1]), "z" if y == BUZZ else str(y), fill=0)
    sheet.save(out)


def teach(drawn: Path, out: Path, rounds: int = 20) -> None:
    import torch
    from torch import nn
    from torch.nn import functional as F

    torch.manual_seed(1)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    data = np.load(drawn)
    x = torch.from_numpy(data["x"]).to(device)
    y = torch.from_numpy(data["y"].astype(np.int64)).to(device)
    held = len(x) // 20
    wide = (24, 40, 64, 80)
    layers: list = []
    for a, b in zip((1, *wide), wide):
        layers += [nn.Conv2d(a, b, 3, padding=1), nn.BatchNorm2d(b), nn.ReLU(), nn.MaxPool2d(2)]
    body = nn.Sequential(*layers).to(device)
    head = nn.Sequential(nn.Dropout(.3), nn.Linear(80 * (H // 16) * (W // 16), 96), nn.ReLU(), nn.Dropout(.2),
                         nn.Linear(96, 5)).to(device)
    both = nn.ModuleList([body, head])
    size = 512
    steps = rounds * ((len(x) - held) // size)
    best = torch.optim.AdamW(both.parameters(), 2e-3, weight_decay=1e-2)
    plan = torch.optim.lr_scheduler.OneCycleLR(best, 4e-3, steps)

    def worn(batch):
        """Light, grain, a hard threshold and a shift, anew each time."""
        n = len(batch)
        ink = 1 - batch.float() / 255
        rand = lambda a, b: torch.rand(n, 1, 1, device=device) * (b - a) + a
        ink = ink * rand(.3, 1.0) + rand(0, .15)
        ink = ink + torch.randn_like(ink) * rand(0, .08)
        hard = torch.rand(n, 1, 1, device=device) < .25
        ink = torch.where(hard, torch.sigmoid((ink - rand(.3, .55)) * 25), ink)
        return ink.roll((int(torch.randint(-2, 3, ())), int(torch.randint(-2, 3, ()))), (1, 2)).clamp(0, 1)[:, None]

    def ready(ink):
        low, high = ink.amin((2, 3), keepdim=True), ink.amax((2, 3), keepdim=True)
        return (ink - low) / (high - low).clamp(min=.2)

    for turn in range(rounds):
        both.train()
        order = torch.randperm(len(x) - held, device=device) + held
        total = 0.0
        for k in range(0, len(order) - size + 1, size):
            at = order[k:k + size]
            loss = F.cross_entropy(head(body(ready(worn(x[at]))).flatten(1)), y[at], label_smoothing=.02)
            best.zero_grad()
            loss.backward()
            best.step()
            plan.step()
            total += float(loss.detach())
        both.eval()
        with torch.no_grad():
            said = torch.cat([head(body(ready(worn(x[k:min(k + size, held)]))).flatten(1)).argmax(1)
                              for k in range(0, held, size)])
        right = float((said == y[:held]).float().mean())
        false = float((said[y[:held] == 0] > 0).float().mean())
        missed = float((said[y[:held] > 0] == 0).float().mean())
        print(f"round {turn + 1}: loss {total / (len(order) // size):.3f}, right {right:.4f} of unseen drawn ones, "
              f"invented {false:.4f}, missed {missed:.4f}", flush=True)
    kept = {}
    for k in range(4):                                  # the normalising folded into the weights
        conv, norm = body[4 * k], body[4 * k + 1]
        scale = norm.weight / torch.sqrt(norm.running_var + norm.eps)
        kept[f"c{k}"] = conv.weight * scale[:, None, None, None]
        kept[f"b{k}"] = (conv.bias - norm.running_mean) * scale + norm.bias
    kept.update(h0=head[1].weight, g0=head[1].bias, h1=head[4].weight, g1=head[4].bias)
    np.savez_compressed(out, **{k: v.detach().cpu().numpy().astype(np.float16) for k, v in kept.items()})
    print("written", out, Path(out).stat().st_size, "bytes")


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    if what == "glyphs":
        glyphs(Path(rest[0]))
    elif what == "draw":
        draw(Path(rest[0]), Path(rest[1]), int(rest[2]), *(int(v) for v in rest[3:4]))
    elif what == "look":
        look(Path(rest[0]), Path(rest[1]))
    else:
        teach(Path(rest[0]), Path(rest[1]))
