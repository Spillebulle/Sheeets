"""Teach `src/sheeets/count_net.npz`: what number stands over a long rest.

    python tools/count_net.py fonts FOLDER          fetch free typefaces (Google Fonts, OFL; about 1 GB read, a tenth kept)
    python tools/count_net.py draw FOLDER OUT.npz 300000 [workers]
    python tools/count_net.py teach OUT.npz src/sheeets/count_net.npz

Every picture it learns from is drawn here, from free typefaces and the music
fonts' digits in `digit_shapes`: a number over a staff's top line or through
it, with words, frames and dirt round it, as a window over a rest is
(`sheeets.count_net.window`).  Nothing of a real piece goes in: pieces are
copyright, and the real ones are what it is tested on (`NOTES.md`, "A reader
for the number over a rest").

`teach` needs PyTorch and is a few minutes on a graphics card; the reader
itself needs numpy only.
"""

from __future__ import annotations

import base64
import random
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

W, H, UNIT, TOP = 96, 72, 15.0, 54.0       # as `sheeets.count_net`
K = 3                                       # drawn this much larger
WORDS = ("a tempo poco rit. molto meno mosso piu Allegro Andante Lento tranquillo rall. cresc. dim. solo "
         "Tamb. S.D. B.D. Cym. Timp. Glock. Xyl. mallets sticks con moto e Maestoso vivo Tempo I rubato in 2 =104 "
         "= 96 accel. Trio ff mp sfz soft damp Tacet Vivace Presto cue Vln. Ob. To Coda D.S. Fine").split(" ")


def fonts(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    get = subprocess.Popen(["curl", "-sL", "https://codeload.github.com/google/fonts/tar.gz/refs/heads/main"],
                           stdout=subprocess.PIPE)
    subprocess.run(["tar", "-xz", "-C", str(folder), "--strip-components=2", "--wildcards",
                    "fonts-main/ofl/*/*.ttf", "fonts-main/ofl/*/METADATA.pb"], stdin=get.stdout, check=True)


def typefaces(folder: Path) -> dict[str, list[str]]:
    """Files by kind: a hand, or print (upright, bold and leaning)."""
    out: dict[str, list[str]] = {"hand": [], "print": []}
    for about in sorted(folder.glob("*/METADATA.pb")):
        text = about.read_text(encoding="utf-8", errors="replace")
        files = sorted(about.parent.glob("*.ttf"))
        if not files or 'subsets: "latin"' not in text or re.search(r"Barcode|Symbols|Icons|Emoji|Redacted|Flow|Libre Barcode", text[:400]):
            continue
        hand = "HANDWRITING" in text
        if not hand and "DISPLAY" in text and hash(about.parent.name) % 3:
            continue
        for file in files[:2 if hand else 3]:
            if file.stat().st_size < 600_000:
                out["hand" if hand else "print"].append(str(file))
    return out


_FACES: dict = {}


def _face(file: str, size: int):
    from PIL import ImageFont

    key = (file, size)
    if key not in _FACES:
        if len(_FACES) > 400:
            _FACES.clear()
        face = ImageFont.truetype(file, size)
        try:
            face.set_variation_by_axes([random.choice((400, 700)) if b"eight" in a["name"] else a["default"]
                                        for a in face.get_variation_axes()])
        except Exception:
            pass
        _FACES[key] = face
    return _FACES[key]


def _text(file: str, text: str, tall: int) -> np.ndarray | None:
    """`text` as ink (0 to 1), cut to its box, about `tall` high."""
    from PIL import Image, ImageDraw

    try:
        face = _face(file, 64)
        box = face.getbbox(text)
        if box[2] - box[0] < 4 or box[3] - box[1] < 8 or box[2] - box[0] > 900:
            return None
        picture = Image.new("L", (box[2] - box[0] + 4, box[3] - box[1] + 4))
        ImageDraw.Draw(picture).text((2 - box[0], 2 - box[1]), text, fill=255, font=face)
    except Exception:
        return None
    box = picture.getbbox()
    if box is None:
        return None
    picture = picture.crop(box)
    wide = max(2, round(picture.width * tall / picture.height))
    return np.asarray(picture.resize((wide, max(2, tall)), Image.BILINEAR)) / 255.0


def _music(number: str, tall: int, shapes: dict, font: str) -> np.ndarray:
    """The number in a music font's digits."""
    from PIL import Image

    parts = []
    for digit in number:
        bits = shapes[font][int(digit)]
        xs = np.nonzero(bits.any(axis=0))[0]
        ys = np.nonzero(bits.any(axis=1))[0]
        cut = Image.fromarray((bits[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1] * 255).astype(np.uint8))
        wide = max(2, round(cut.width * tall / cut.height))
        soft = np.asarray(cut.resize((wide, tall), Image.BICUBIC)) / 255.0
        parts += [np.clip((soft - .5) * 3 + .5, 0, 1), np.zeros((tall, random.randint(0, max(1, tall // 10))))]
    return np.concatenate(parts[:-1], axis=1)


def _bent(ink: np.ndarray, slant: float, turn: float, wave: float) -> np.ndarray:
    """Leaned, turned and a little uneven, as a hand writes."""
    from scipy import ndimage

    pad = ink.shape[0] // 3
    ink = np.pad(ink, pad)
    h, w = ink.shape
    y, x = np.mgrid[:h, :w].astype(float)
    cy, cx = h / 2, w / 2
    a, b = y - cy, x - cx
    yy = cy + a * np.cos(turn) - b * np.sin(turn)
    xx = cx + b * np.cos(turn) + a * np.sin(turn) + slant * a
    if wave:
        for field in (yy, xx):
            field += ndimage.zoom(np.random.normal(0, wave, (4, 4)), (h / 4, w / 4), order=3)[:h, :w]
    out = ndimage.map_coordinates(ink, [yy, xx], order=1)
    rows, columns = np.nonzero(out.max(axis=1) > .3)[0], np.nonzero(out.max(axis=0) > .3)[0]
    return out[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1] if rows.size and columns.size else ink


def _lay(page: np.ndarray, ink: np.ndarray, x: float, y: float) -> None:
    """Ink put on the page with its corner at x, y (drawn size)."""
    x0, y0 = int(round(x)), int(round(y))
    a, b = max(0, -y0), max(0, -x0)
    part = ink[a:a + max(0, page.shape[0] - max(0, y0)), b:b + max(0, page.shape[1] - max(0, x0))]
    if part.size:
        at = page[max(0, y0):max(0, y0) + part.shape[0], max(0, x0):max(0, x0) + part.shape[1]]
        np.maximum(at, part, out=at)


def one(faces: dict, shapes: dict) -> tuple[np.ndarray, int]:
    """(picture, the number or 0)."""
    from scipy import ndimage

    r = random.random
    u = UNIT * K
    page = np.zeros((H * K, W * K))
    line = TOP * K + random.uniform(-.25, .25) * u
    thick = random.choice((2, 3, 4, 5, 6, 8))
    lean = random.uniform(-.02, .02)
    dark = 1.0 if r() < .7 else random.uniform(.3, .9)
    gap = u * random.uniform(.95, 1.05)
    columns = np.arange(W * K)
    for k in range(2):
        for x in columns:
            y = line + k * gap + lean * (x - W * K / 2)
            page[int(y - thick / 2):int(y + thick / 2) + 1, x] = dark
    if r() < .04:
        page[:] = 0                                     # one thick line of its own, or none seen
    kind = r()
    number = 0
    if kind < .84:
        number = random.choice((1, 2, 3, 4, 5, 6, 7, 8, 9)) if r() < .5 else random.randint(10, 99) if r() < .93 \
            else random.randint(100, 260)
    tall = int(u * random.uniform(1.15, 2.5))
    text = str(number) if number else None
    framed = False
    if text is None and r() < .35:                      # a rehearsal mark, a bar's number: in a frame
        text, framed = (str(random.randint(1, 260)) if r() < .6 else random.choice("ABCDEFGHIJKLM")), True
    elif text is None and r() < .5:
        text = random.choice((random.choice(WORDS), random.choice("abcdefghklmnopqrstuvwxyzABCDEFGHKLMNPQRSTUVWXYZ?!&+*")))
    ink = None
    if text:
        for _ in range(20):
            way = r()
            if way < .38 and text.isdigit():
                ink = _music(text, tall, shapes, random.choice(list(shapes)))
            else:
                ink = _text(random.choice(faces["hand" if way > .72 else "print"]), text, tall)
            if ink is not None and ink.shape[1] < 4.6 * u:
                hand = way > .72
                ink = _bent(ink, random.uniform(-.05, .3) if r() < .4 else 0, random.gauss(0, .07 if hand else .02),
                            random.uniform(0, 1.6) * K * tall / 90 if hand or r() < .2 else 0)
                break
            ink = None
        if ink is None:
            number = 0
        else:
            fat = r()
            if fat < .12:
                ink = ndimage.grey_dilation(ink, (3, 3))
            elif fat < .2 and tall > 1.6 * u:
                ink = ndimage.grey_erosion(ink, (3, 3))
            h, w = ink.shape
            foot = line - u * (random.uniform(.05, .9) if r() < .72 else random.uniform(-1.05, .1))
            foot = max(foot, h + 2)
            x = W * K / 2 - w / 2 + u * (random.gauss(0, .35) if r() < .8 else random.uniform(-1.3, 1.3))
            x = min(max(x, 3), W * K - w - 3)
            tone = 1.0 if r() < .75 else random.uniform(.4, .9)
            _lay(page, ink * tone, x, foot - h)
            if framed:
                a, t = int(.3 * u), random.choice((2, 3, 5))
                box = np.zeros((h + 2 * a, w + 2 * a))
                if r() < .7:
                    box[:t] = box[-t:] = 1
                    box[:, :t] = box[:, -t:] = 1
                else:
                    y, z = np.mgrid[:box.shape[0], :box.shape[1]]
                    d = np.hypot((y - box.shape[0] / 2) / (box.shape[0] / 2), (z - box.shape[1] / 2) / (box.shape[1] / 2))
                    box[abs(d - .95) < .05] = 1
                _lay(page, box, x - a, foot - h - a)
            # what stands beside it or over it
            if r() < .4:
                word = " ".join(random.sample(WORDS, random.randint(1, 3)))
                other = _text(random.choice(faces["print" if r() < .7 else "hand"]), word, int(u * random.uniform(.7, 1.6)))
                if other is not None:
                    room = foot - h - .15 * u
                    way = r()
                    if way < .6 and room > 4:
                        _lay(page, other, random.uniform(-.7, .7) * other.shape[1], room - other.shape[0] - r() * u)
                    elif way < .8:
                        _lay(page, other, x - other.shape[1] - random.uniform(.35, 1.5) * u, foot - h * r() - other.shape[0] / 2)
                    else:
                        _lay(page, other, x + w + random.uniform(.35, 1.5) * u, foot - h * r() - other.shape[0] / 2)
    elif r() < .5:                                      # a fermata, a stroke, a slur
        y, z = np.mgrid[:int(u * 1.2), :int(u * 2.4)]
        d = np.hypot((y - u * 1.2) / (u * 1.1), (z - u * 1.2) / (u * 1.1))
        arc = (abs(d - .95) < .05).astype(float)
        arc[int(u * .8):int(u * 1.05), int(u * 1.1):int(u * 1.35)] = 1
        _lay(page, arc, W * K / 2 - u * 1.2 + random.gauss(0, u / 2), line - u * random.uniform(1.4, 2.4))
    if r() < .25:                                       # a stem, a bracket's end, a barline
        at = random.choice((random.randint(0, int(.6 * u)), W * K - 1 - random.randint(0, int(.6 * u))))
        y = random.randint(0, H * K - 10)
        page[y:y + random.randint(10, int(3 * u)), at:at + random.choice((2, 4, 6))] = 1
    for _ in range(random.choice((0, 0, 0, 1, 3, 12))):
        y, x, s = random.randrange(H * K), random.randrange(W * K), random.choice((1, 2, 3, 5))
        page[y:y + s, x:x + s] = random.random()
    page = ndimage.gaussian_filter(page, random.uniform(.6, 3.2))
    small = page[:H * K, :W * K].reshape(H, K, W, K).mean(axis=(1, 3))
    return (255 - np.clip(small * 255, 0, 255)).astype(np.uint8), number


def _many(job: tuple) -> tuple[np.ndarray, np.ndarray]:
    faces, shapes, count, seed = job
    random.seed(seed)
    np.random.seed(seed)
    pairs = [one(faces, shapes) for _ in range(count)]
    return np.stack([p[0] for p in pairs]), np.array([p[1] for p in pairs])


def draw(folder: Path, out: Path, count: int, workers: int = 3) -> None:
    from concurrent.futures import ProcessPoolExecutor

    from sheeets.digit_shapes import SHAPES
    from sheeets.digits import SIZE

    shapes: dict = {}
    for font, digit, packed in SHAPES:
        bits = np.unpackbits(np.frombuffer(base64.b64decode(packed), np.uint8))[:SIZE * SIZE]
        shapes.setdefault(font, {})[int(digit)] = bits.reshape(SIZE, SIZE)
    shapes = {font: digits for font, digits in shapes.items() if len(digits) == 10}
    faces = typefaces(folder)
    print({k: len(v) for k, v in faces.items()}, "typefaces,", len(shapes), "music fonts", flush=True)
    jobs = [(faces, shapes, 1000, seed) for seed in range(count // 1000)]
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(_many, jobs))
    np.savez(out, x=np.concatenate([d[0] for d in done]), y=np.concatenate([d[1] for d in done]))
    print("drawn", sum(len(d[1]) for d in done), flush=True)


def teach(drawn: Path, out: Path, rounds: int = 24) -> None:
    import torch
    from torch import nn
    from torch.nn import functional as F

    torch.manual_seed(1)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    data = np.load(drawn)
    x = torch.from_numpy(data["x"]).to(device)
    numbers = data["y"]
    y = np.full((len(numbers), 3), 10)
    for k, n in enumerate(numbers):
        if n:
            for j, c in enumerate(str(n)[:3]):
                y[k, j] = int(c)
    y = torch.from_numpy(y).to(device)
    held = len(x) // 20
    wide = (24, 40, 64, 80)
    layers: list = []
    for a, b in zip((1, *wide), wide):
        layers += [nn.Conv2d(a, b, 3, padding=1), nn.BatchNorm2d(b), nn.ReLU(), nn.MaxPool2d(2)]
    body = nn.Sequential(*layers).to(device)
    head = nn.Sequential(nn.Dropout(.3), nn.Linear(80 * (H // 16) * (W // 16), 96), nn.ReLU(), nn.Dropout(.2),
                         nn.Linear(96, 33)).to(device)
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
        ink = ink * rand(.45, 1.0) + rand(0, .15)
        ink = ink + torch.randn_like(ink) * rand(0, .09)
        hard = torch.rand(n, 1, 1, device=device) < .25
        ink = torch.where(hard, torch.sigmoid((ink - rand(.3, .55)) * 25), ink)
        return ink.roll((int(torch.randint(-2, 3, ())), int(torch.randint(-3, 4, ()))), (1, 2)).clamp(0, 1)[:, None]

    def ready(ink):
        low, high = ink.amin((2, 3), keepdim=True), ink.amax((2, 3), keepdim=True)
        return (ink - low) / (high - low).clamp(min=.2)

    for turn in range(rounds):
        both.train()
        order = torch.randperm(len(x) - held, device=device) + held
        total = 0.0
        for k in range(0, len(order) - size + 1, size):
            at = order[k:k + size]
            loss = F.cross_entropy(head(body(ready(worn(x[at]))).flatten(1)).view(-1, 11), y[at].view(-1), label_smoothing=.02)
            best.zero_grad()
            loss.backward()
            best.step()
            plan.step()
            total += float(loss.detach())
        both.eval()
        with torch.no_grad():
            right = sum(int((head(body(ready(worn(x[k:min(k + size, held)]))).flatten(1)).view(-1, 3, 11).argmax(2)
                             == y[k:min(k + size, held)]).all(1).sum()) for k in range(0, held, size))
        print(f"round {turn + 1}: loss {total / (len(order) // size):.3f}, right {right / held:.4f} of unseen drawn ones", flush=True)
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
    if what == "fonts":
        fonts(Path(rest[0]))
    elif what == "draw":
        draw(Path(rest[0]), Path(rest[1]), int(rest[2]), *(int(v) for v in rest[3:4]))
    else:
        teach(Path(rest[0]), Path(rest[1]))
