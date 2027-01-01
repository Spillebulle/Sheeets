"""Made-up percussion parts with several instruments on one staff, for `some-walk.mjs`: a middle one, one with more than ten places, and one of a
single drum.  Writes them, a token and a worker's token into a fresh data folder.   python app/tools/seed_some.py <data folder>   (from the repository's top)"""
import pathlib, random, sys
sys.path[:0] = ["src", "."]
from xml.etree import ElementTree as ET
from sheeets.server import auth
from sheeets.server.config import Settings
from sheeets.server.store import Store
from tests.test_share import level, part, text

data = pathlib.Path(sys.argv[1]); store = Store(Settings(data=data))
account = auth.create_account(store, "walk", "a-long-password-for-a-walk")
(data / "token").write_text(auth.new_token(store, account, "walk")); (data / "w").write_text(auth.new_token(store, account, "w", kind="worker"))
r = random.Random(5)
def bar(places, name=None, *more):
    """A bar of these places, its first word a name over it."""
    out = [text(name, "instrument")] if name else []
    for _ in range(4):
        out += [one + (":" + r.choice(places) if r.random() < .8 else "") for one in r.choice((["q"], ["e", "e"], ["e", "s", "s"], ["e", "e"]))]
    return [*out[:1], *more, *out[1:]] if name else [*more, *out]
def passage(n, places, name):
    return [bar(places, name if not k else None) for k in range(n)]
middle = [*passage(8, ["s"], "Snare Drum"), *passage(12, ["s", "b", "s", "bs"], "To Perc."), *passage(4, ["s"], "Triangle"), *passage(4, ["s"], "Sus. Cym.")]
middle[8].insert(1, level("mf")); middle[20].insert(1, level("p")); middle[14].insert(0, level("f"))
many = [*passage(6, ["b", "s", "tx", "f"], "To Perc."), *passage(4, ["s"], "Snare Drum"), *passage(6, ["s"], "Tambourine"), *passage(8, ["b", "s", "tx", "f"], "Drum Kit"),
        *passage(4, ["s"], "Triangle"), *passage(6, ["b", "s"], "To Perc."), *passage(6, ["s", "f"], "Bongos"), *passage(4, ["b"], "Bass Drum")]
many[30].insert(0, text("To Whipstick", "instrument"))
for name, bars in (("middle", middle), ("many", many), ("one", passage(12, ["s"], "Snare Drum"))):
    tree = part(*bars); ET.indent(tree)
    tree.write(data / f"{name}.musicxml", encoding="UTF-8", xml_declaration=True)
