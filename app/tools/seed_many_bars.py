"""A made-up piece with one doubt about many bars (an odd notehead on one line), one about a time signature, and a Dal Segno not read surely.
From the repository's top, on a local server's data folder (`seed_tunes.py` makes one, with its token):  python app/tools/seed_many_bars.py <data folder>"""
import json, pathlib, random, sys
sys.path[:0] = ["src", ".", "tests"]
import fitz
from fastapi.testclient import TestClient
from sheeets import grouped, jumps
from sheeets.server.app import create_app
from sheeets.server.config import Settings
from sheeets.transcribe import Doubt
from tests.test_part_maps import bar, file_of
from tests.test_server_actions import finish

data = pathlib.Path(sys.argv[1])
client = TestClient(create_app(Settings(data=data)), headers={"Authorization": f"Bearer {(data / 'token').read_text()}"})
worker = {"Authorization": "Bearer " + (data / "w").read_text()}
r, odd = random.Random(7), [2, 5, 6, 9, 14, 21, 22, 23, 30, 37]
bars = [bar(r, k + 1) for k in range(48)]
for at in odd:
    pitch = bars[at].findall("note")[1].find("pitch")
    pitch.find("step").text, pitch.find("octave").text = "G", "5"
tree, _ = file_of([bars])
part = tree.getroot().find("part")
jumps._put_in(part[4], "segno")
doubts = [Doubt("notehead-differs", "crosses", page=1, part="P1", staff=1, measure=at, number=str(at + 1), seen=[("x", "G5", 1.0)]) for at in odd]
doubts += [Doubt("bar-length", "adds up to 1 of a whole note where the metre asks for 3/4", page=1, part="P1", staff=1, measure=at, number=str(at + 1)) for at in (10, 11, 12, 13)]
listed = [{k: v for k, v in vars(d).items() if v is not None and k not in ("seen", "cause")} for d in grouped.together(tree, doubts)]
listed.append(jumps.unread(1, part, 40, "Dal Segno", "above"))
paper = fitz.open()
paper.new_page(width=595, height=842).insert_text((40, 60), "sheet 1")
made = client.post("/api/pieces", files={"files": ("i.pdf", paper.tobytes(), "application/pdf")}, data={"title": "Invented odd heads", "read": "1"}).json()["piece"]["id"]
finish(client, worker, tree, listed)
print(made)
