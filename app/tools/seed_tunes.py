"""Made-up pieces for `two-tunes-walk.mjs` and `save-places-walk.mjs`: 97 bars on two pages, markings on some, the same music numbered through and from 1
again at its second tune, each read twice.  From the repository's top, before or beside a local server on that data folder:
    python app/tools/seed_tunes.py <data folder> <name> ...        (ids in <data folder>/ids.json as <name>/through and <name>/again, the token in token)"""
import sys, json, pathlib
sys.path[:0]=["src",".","tests"]
import tests.test_numbers_again as t
t.A, t.B = 46, 50
t.THROUGH=[str(k+1) for k in range(96)]; t.AGAIN=[str(k+1) for n in (46,50) for k in range(n)]
import fitz
from fastapi.testclient import TestClient
from sheeets.server import auth
from sheeets.server.app import create_app
from sheeets.server.config import Settings
from sheeets.server.store import Store
from tests.test_server_viewer import add, ink, push
data=pathlib.Path(sys.argv[1]); store=Store(Settings(data=data))
first=not (data/"token").exists()
import json as _j
if first:
    acc=auth.create_account(store,"walk","a-long-password-for-a-walk"); token=auth.new_token(store,acc,"walk"); (data/"token").write_text(token); (data/"w").write_text(auth.new_token(store,acc,"w",kind="worker"))
token=(data/"token").read_text()
c=TestClient(create_app(Settings(data=data)),headers={"Authorization":f"Bearer {token}"}); w={"Authorization":"Bearer "+(data/"w").read_text()}
def pdf():
    d=fitz.open()
    for k in range(2): d.new_page(width=595,height=842).insert_text((40,60),f"sheet {k+1}")
    return d.tobytes()
ids=_j.loads((data/"ids.json").read_text()) if (data/"ids.json").exists() else {}
for copy_ in sys.argv[2:]:
  for name,n in (("through",t.THROUGH),("again",t.AGAIN)):
    made=c.post("/api/pieces",files={"files":("i.pdf",pdf(),"application/pdf")},data={"title":"Invented two tunes","read":"1"}).json()["piece"]["id"]
    v=t.finish(c,w,t.tunes(n),[t.doubt(k,n) for k in (1,50)],pages=t.pages_of(46))
    push(c,made,*(add(ink(f"{copy_}-{name}-{k:02}",v,k)) for k in (1,20,45,46,47,60,80)))
    c.post(f"/api/pieces/{made}/rescan"); f=t.tunes(n,extra=3); nn=t.numbers_of(f)
    t.finish(c,w,f,[t.doubt(k,nn) for k in (1,2,51,52)],pages=t.pages_of(47))
    ids[f"{copy_}/{name}"]=made
(data/"ids.json").write_text(json.dumps(ids)); print(ids)
