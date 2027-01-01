"""A piece of several printed parts split into pieces of their own
(`POST /api/pieces/<id>/split`, one part a call).

The piece itself is not touched.  What a new piece takes along is what is
that part's, of the version shown:

* its music, as if it had been read alone (`papers.by_itself`);
* its pages of the original and no others, so the app and a later reading see
  the paper this player has.  A sheet with two cards on it is in both pieces;
* its doubts, with their answers, at its own bars and pages, and what the
  other readings had of it, which those doubts offer;
* its proofread marks and remarks;
* the markings on its bars and on its pages, drawn on whichever version: each
  is put on the bar it is on now.  One that has no bar now belongs to nobody
  and stays with the piece alone (`unplaced`);
* the piece's details and settings, unless the file is a book of pieces.

Not its earlier versions (they are of the whole), nor its set lists.

The same for some of the instruments on one staff (`leave`, `sharing`), of a
printed part or of a piece that is one part: still on that staff, every bar
kept, with rests where only the others play.  Its markings all go along, also
those at a bar that is a rest now.
"""

from __future__ import annotations

import json
import re
import time
from typing import Callable, Sequence
from xml.etree import ElementTree as ET

import fitz
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from .. import front_matter, many_bars, page_spans, papers, share
from . import auth, details, duplicate, events, render, sharing, viewer
from .offers import OWN_SECOND_READING, PAGE_READINGS, SECOND_READING
from .store import Store

_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
_PAGE = re.compile(r"\bpage (\d+)\b")
# What the whole was made of says nothing about one part of it.
_OF_THE_WHOLE = ("several-parts",)


class Wanted(BaseModel):
    part: str                    # the first of its parts in the file, as `parts` says
    id: str | None = None        # the new piece's, chosen by the device: sent twice it is one piece
    # Only some of its instruments: the keys of the rows left out (`instruments` gives them), those not decided, which
    # stay in with a doubt, and the version they were chosen in.
    leave: list[str] | None = None
    undecided: list[str] = []
    version: str | None = None


def title_of(piece: str, paper: papers.Paper, name: str, several: bool) -> str:
    """"<the piece>: <the part>"; in a book of pieces, the part's own piece."""
    whole = paper.title if several and paper.title else piece
    return f"{whole[:duplicate.TITLE_MOST - 2 - len(name)]}: {name}" if name else whole


def pages_of(report: dict, tree: ET.ElementTree, paper: papers.Paper) -> list[int]:
    """Its pages of the original, from 1, in order; none where nothing says."""
    spans = [s for s in report.get("pages") or [] if isinstance(s, dict)]
    if not page_spans.apart(spans):
        return []
    return sorted({s["page"] for s in page_spans.of_part(spans, paper.parts[0], page_spans.ids_of(tree))
                   if isinstance(s.get("page"), int)})


def report_of(report: dict, tree: ET.ElementTree, paper: papers.Paper, name: str) -> tuple[dict, dict[int, int]]:
    """Its own sidecar, and where each of its doubts was in the whole one's list."""
    pages = {page: k + 1 for k, page in enumerate(pages_of(report, tree, paper))}

    def there(one: dict) -> bool:
        """Whether it is about this part: by its part, else by its page, else it is everybody's."""
        if one.get("part"):
            return one["part"] in paper.parts
        return not pages or one.get("page") is None or one["page"] in pages

    def moved(one):
        """A thing of the sidecar with its bar and its page counted from its own first."""
        if isinstance(one, list):
            return [moved(v) for v in one if not isinstance(v, dict) or there(v)]
        if not isinstance(one, dict):
            return one
        out = {key: moved(v) if isinstance(v, (dict, list)) and key not in ("box", "suggestions") else v for key, v in one.items()}
        for key in ("measure", "first_measure"):
            if isinstance(out.get(key), int):
                out[key] = max(out[key] - paper.first, 0)
        if pages and isinstance(out.get("page"), int):
            out["page"] = pages.get(out["page"], out["page"])
        return out

    def words(text):
        return _PAGE.sub(lambda m: f"page {pages.get(int(m[1]), m[1])}", text) if isinstance(text, str) else text

    doubts, came = [], {}
    for at, doubt in enumerate(report.get("doubts") or []):
        if not isinstance(doubt, dict) or doubt.get("kind") in _OF_THE_WHOLE or not there(doubt):
            continue
        mine = moved(doubt)
        mine.pop("no", None)        # (a piece of its own counts its own from 1)
        many_bars.moved(mine, lambda bar: max(bar - paper.first, 0))
        mine.update({key: words(mine[key]) for key in ("detail", "resolved") if mine.get(key)})
        if isinstance(mine.get("suggestions"), list):
            mine["suggestions"] = [words(s) for s in mine["suggestions"]]
        came[at] = len(doubts)
        doubts.append(mine)
    spans = page_spans.of_part([s for s in report.get("pages") or [] if isinstance(s, dict)], paper.parts[0], page_spans.ids_of(tree))
    fields = ((report.get("front_matter") or {}).get("fields") or {}).items()
    front = moved(report["front_matter"]) if isinstance(report.get("front_matter"), dict) else None
    if front and isinstance(front.get("fields"), dict):
        # (what heads the whole is the first part's in a book of pieces: only what stands on a page of its own)
        front["fields"] = {role: front["fields"][role] for role, entry in fields if isinstance(entry, dict) and there(entry)
                           and (entry.get("page") is not None or not paper.title)}
    mark = f"{name}: "
    out = {**{key: value for key, value in report.items() if key not in ("printed_parts", "readings", "drawing")},
           "measures": paper.end - paper.first, "doubts": doubts,
           "pages": [{key: value for key, value in moved(s).items() if key not in ("part", "parts")} for s in spans],
           "warnings": [words(line[len(mark):]) for line in report.get("warnings") or [] if name and str(line).startswith(mark)]}
    if "front_matter" in report:
        out["front_matter"] = front
    if "staff_text" in report:
        out["staff_text"] = moved(report["staff_text"]) if report["staff_text"] else None
    if isinstance(report.get("review_order"), list):
        out["review_order"] = [came[at] for at in report["review_order"] if at in came]
    return out, came


def beside(data: bytes, paper: papers.Paper) -> bytes | None:
    """Another reading of the whole (`offers.SECOND_READING` and its like), of this part."""
    tree = ET.ElementTree(ET.fromstring(data))
    root = tree.getroot()
    if any(p not in page_spans.ids_of(tree) for p in paper.parts):
        return None
    for holder in (root, root.find("part-list")):
        for child in list(holder) if holder is not None else ():
            if child.tag in ("part", "score-part", "part-group") and child.get("id") not in paper.parts:
                holder.remove(child)
    for part in root.findall("part"):
        bars = part.findall("measure")
        empty = next((k for k, bar in enumerate(bars) if bar.find("note") is not None), 0)
        papers._begun(part, min(empty, paper.first))
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def music_of(tree: ET.ElementTree, paper: papers.Paper, name: str, several: bool, piece: str) -> bytes:
    made = papers.by_itself(tree, paper, several)
    if several:
        for creator in made.getroot().findall("identification/creator") if paper.at else ():
            made.getroot().find("identification").remove(creator)
        if paper.title:
            front_matter.set_field(made, "title", paper.title)
    elif not front_matter.fields(made).get("title"):
        # (a file that states none is headed by what its piece is called: here with the part's name besides)
        front_matter.set_field(made, "title", piece)
    if name:
        front_matter.set_field(made, "part", name)
    front_matter.renumber(made)
    return ET.tostring(made.getroot(), encoding="UTF-8", xml_declaration=True)


def by_one_player(made: bytes, part_id: str, own: dict, body: Wanted, whole: str, others: dict[str, bytes]) -> tuple[bytes, dict, dict[int, int], share.Made, str]:
    """Some of the instruments of `made`, a part's file: the file, its
    sidecar, where its doubts were in `own`'s list, how it was made and what it is called.
    `others`, the other readings of the part, become readings of this in place."""
    tree = ET.ElementTree(ET.fromstring(made))
    rows = share.rows(tree, part_id, own.get("doubts") or [])
    leave, undecided = set(body.leave or ()), set(body.undecided)
    if not leave:
        raise HTTPException(422, "Nothing is left out: choose what this player does not play.")
    if leave & undecided or undecided - {row.key for row in rows}:
        raise HTTPException(409, "The music is no longer as it was when this was chosen. Open the list again.")
    chosen = [row for row in rows if row.key not in leave | undecided]
    if not chosen:
        raise HTTPException(422, "Choose something to play.")
    try:
        done = share.only(tree, part_id, leave)
    except share.Refused as refused:
        raise HTTPException(409, str(refused)) from None
    other = sharing.readings(tree, part_id, leave, own, others)
    others.update({key: one.data for key, one in other.items()})
    report, came = sharing.doubts(own, done, part_id, [row for row in rows if row.key in undecided], other)
    name = sharing.called(chosen)
    front_matter.set_field(done.tree, "part", name)
    front_matter.renumber(done.tree)
    return ET.tostring(done.tree.getroot(), encoding="UTF-8", xml_declaration=True), report, came, done, \
        f"{whole}, {name}" if whole and not share.instruments.in_text(whole) else name


def original(path, pages: Sequence[int]) -> bytes:
    """These pages of a PDF, as they are in it."""
    with fitz.open(path) as whole, fitz.open() as out:
        for page in pages:
            out.insert_pdf(whole, from_page=page - 1, to_page=page - 1)
        return out.tobytes(garbage=3, deflate=True)


def placed(marking: dict, version: str, staves: range, paper: papers.Paper, pages: dict[int, int],
           maps: Callable[[str], dict]) -> dict | None | bool:
    """A marking at its place in the new piece (its anchors, still without the
    new version's id); None: another part's; False: it has no place now."""
    out = dict(marking)
    for end in ("anchor", "to"):
        at = marking.get(end)
        if not isinstance(at, dict):
            continue
        if at["surface"] == "scan":
            if at["page"] not in pages:
                return None
            out[end] = {**at, "page": pages[at["page"]]}
            continue
        staff, bar = at.get("staff") or 0, at["measure"]
        if at["version"] != version:
            said = maps(at["version"])
            own = said.get(f"{at['version']}/{staff}")
            if own is not None:
                staff, bar = own[2 * bar:2 * bar + 2] if 2 * bar + 1 < len(own) else (None, None)
            else:
                row = said.get(at["version"]) or []
                bar = row[bar] if bar < len(row) else None
            if staff is None or bar is None:
                return False
        if staff not in staves or not paper.first <= bar < paper.end:
            return None
        out[end] = {**at, "staff": staff - staves.start, "measure": bar - paper.first}
    return out


def install(app: FastAPI, store: Store, require_device, drawings) -> None:
    def whole_of(device, piece_id: str, one: bool = False):
        """`one`: a piece that is a single part will do, as its only part."""
        with store.db(write=False) as db:
            piece = db.execute("SELECT * FROM pieces WHERE id = ? AND account_id = ?", (piece_id, device.account_id)).fetchone()
            row = piece and db.execute("SELECT * FROM versions WHERE id = ?", (piece["current_version_id"],)).fetchone()
        if piece is None:
            raise HTTPException(404, "There is no such piece.")
        if row is None:
            raise HTTPException(409, "This piece has not been read yet.")
        tree = ET.parse(store.blob_path(row["musicxml_sha"]))
        found = papers.groups(tree)
        ids = page_spans.ids_of(tree)
        if not found and one and len(ids) == 1:
            found = [papers.Paper((ids[0],), 0, 0, len(tree.getroot().find("part").findall("measure")))]
        if not found and one:
            raise HTTPException(409, "These are the parts of one score. Make a part of it a piece of its own first.")
        if not found:
            raise HTTPException(409, "This piece is one part, or the parts of one score: there is nothing to split.")
        report = json.loads(store.blob_path(row["doubts_sha"]).read_bytes())
        starts, staff = [], 0
        for paper in found:
            many = viewer.staves_in(tree, paper.parts)
            starts.append(range(staff, staff + many))
            staff += many
        return piece, row, tree, found, report, starts

    def marks_of(db, piece_id: str):
        return [(one, json.loads(one["body_json"])) for one in db.execute(
            "SELECT * FROM annotations WHERE piece_id = ? AND removed = 0 ORDER BY created", (piece_id,))]

    def made_before(db, device, piece_id: str) -> dict[str, str]:
        out = {}
        for row in db.execute("SELECT v.piece_id, v.provenance_json FROM versions v JOIN pieces p ON p.id = v.piece_id "
                              "WHERE p.account_id = ? AND v.provenance_json LIKE '%\"split_from\"%' ORDER BY v.created", (device.account_id,)):
            said = json.loads(row["provenance_json"])
            if (said.get("split_from") or {}).get("piece") == piece_id and not said.get("copied_from") and "leave" not in said["split_from"]:
                out[said["split_from"]["part"]] = row["piece_id"]
        return out

    @app.get("/api/pieces/{piece_id}/split")
    def parts(piece_id: str, device: auth.Device = Depends(require_device)):
        """What splitting would make: each printed part, its pages of the
        original, and the piece made of it before, if it is still there."""
        piece, row, tree, found, report, starts = whole_of(device, piece_id)
        several = papers.titled(found)
        with store.db(write=False) as db:
            marks, made = marks_of(db, piece_id), made_before(db, device, piece_id)
        maps = lambda old: app.state.maps_between(old, row["id"])       # noqa: E731
        out, unplaced = [], set()
        for paper, staves in zip(found, starts):
            name = papers.called(tree, paper)
            pages = {page: k + 1 for k, page in enumerate(pages_of(report, tree, paper))}
            where = [(one["id"], placed(body, row["id"], staves, paper, pages, maps)) for one, body in marks]
            unplaced |= {key for key, got in where if got is False}
            out.append({"part": paper.parts[0], "name": name, "title": title_of(piece["title"], paper, name, several),
                        "bars": paper.end - paper.first, "pages": list(pages), "markings": sum(bool(got) for _, got in where),
                        "piece": made.get(paper.parts[0]),
                        "choose": len(paper.parts) == 1 and share.may_choose(tree, paper.parts[0])})
        return {"parts": out, "unplaced": len(unplaced)}

    @app.get("/api/pieces/{piece_id}/split/instruments")
    def choices(piece_id: str, part: str | None = None, device: auth.Device = Depends(require_device)):
        """What stands on the staff of one part, a row each, for a player to take some of."""
        piece, row, tree, found, report, _ = whole_of(device, piece_id, one=True)
        paper = next((paper for paper in found if part is None or paper.parts[0] == part), None)
        if paper is None or part is None and len(found) > 1:
            raise HTTPException(422, "Choose a part of this piece.")
        name, several = papers.called(tree, paper), papers.titled(found)
        rows, made = [], papers.by_itself(tree, paper, several)
        if len(paper.parts) == 1:
            own, _came = report_of(report, tree, paper, name)
            measures = made.getroot().find("part").findall("measure")
            rows = sharing.said(share.rows(made, paper.parts[0], own["doubts"]), measures)
        return {"version": row["id"], "part": paper.parts[0], "name": name, "title": piece["title"], "bars": paper.end - paper.first, "rows": rows}

    @app.post("/api/pieces/{piece_id}/split")
    def split(piece_id: str, body: Wanted, device: auth.Device = Depends(require_device)):
        """One printed part as a piece of its own."""
        if body.id is not None and not _ID.match(body.id):
            raise HTTPException(422, "That is not an id a piece can have.")
        piece, row, tree, found, report, starts = whole_of(device, piece_id, one=body.leave is not None)
        if body.version is not None and body.version != row["id"]:
            raise HTTPException(409, "The piece has changed since this was chosen. Open the list again.")
        k = next((k for k, paper in enumerate(found) if paper.parts[0] == body.part), None)
        if k is None:
            raise HTTPException(422, "Choose a part of this piece.")
        paper, several, name = found[k], papers.titled(found), papers.called(tree, found[k])
        pages = pages_of(report, tree, paper)
        fresh, version, now = body.id or store.new_id(), store.new_id(), time.time()
        music = music_of(tree, paper, name, several, piece["title"])
        own, came = report_of(report, tree, paper, name)
        with store.db(write=False) as db:
            files = {one["name"]: one["sha"] for one in db.execute("SELECT name, sha FROM version_files WHERE version_id = ?", (row["id"],))}
        others = {}
        for key in (SECOND_READING, OWN_SECOND_READING):
            mine = beside(store.blob_path(files[key]).read_bytes(), paper) if key in files else None
            if mine:
                others[key] = mine
        done = None
        if body.leave is not None:
            if len(paper.parts) != 1:
                raise HTTPException(422, "This part is written on staves of its own: split it from the others instead.")
            if len(found) == 1:             # (all there is: what was said of the whole is said of this)
                own["warnings"] = report.get("warnings") or []
            music, own, kept_at, done, name = by_one_player(music, paper.parts[0], own, body, name if len(found) > 1 else "", others)
            came = {at: kept_at[new] for at, new in came.items() if new in kept_at}
        with store.db(write=False) as db:
            uploads = db.execute("SELECT * FROM uploads WHERE piece_id = ? ORDER BY position", (piece_id,)).fetchall()
            marks = marks_of(db, piece_id)
        numbered = {page: at + 1 for at, page in enumerate(pages)}
        if not pages:                       # nothing says which are its: all of them
            kept = [dict(one) for one in uploads]
            numbered = {page: page for page in range(1, 1 + max([len(uploads), *(
                b[end]["page"] for _, b in marks for end in ("anchor", "to") if (b.get(end) or {}).get("surface") == "scan")]))}
        elif uploads and uploads[0]["media_type"] == render.PDF:
            sha = store.put_blob(original(store.blob_path(uploads[0]["sha"]), pages))
            kept = [{**dict(uploads[0]), "sha": sha}]
        else:
            kept = [{**dict(uploads[page - 1]), "position": at} for at, page in enumerate(pages) if page <= len(uploads)]
        if PAGE_READINGS in files:
            seen = json.loads(store.blob_path(files[PAGE_READINGS]).read_bytes())
            others[PAGE_READINGS] = json.dumps({str(new): seen[str(old)] for old, new in numbered.items() if str(old) in seen}).encode()
        maps = lambda old: app.state.maps_between(old, row["id"])       # noqa: E731
        moved = [(one, got) for one, b in marks if (got := placed(b, row["id"], starts[k], paper, numbered, maps))]
        provenance = {**{key: value for key, value in json.loads(row["provenance_json"]).items()
                         if key not in ("edited", "imported", "decision", "part_of", "copied_from", "split_from")},
                      "decision": f"split from {piece['title']}: {name}", "device": device.label,
                      "split_from": {"piece": piece_id, "version": row["id"], "part": body.part, **({} if done is None else {
                          "leave": sorted(set(body.leave)), "undecided": sorted(set(body.undecided))})}}
        rests = set(done.emptied) if done else set()
        answer = {"piece": fresh, "part": body.part, "name": name, **({} if done is None else {
            "kept": done.kept, "left": done.left, "rests": len(rests), "markings": len(moved),
            "at_rests": sum(any((got.get(end) or {}).get("measure") in rests for end in ("anchor", "to")) for _, got in moved),
            "asked": sum(d["kind"] in (sharing.LEFT_OUT, sharing.UNDECIDED) for d in own["doubts"])})}

        with store.db() as db:
            taken = db.execute("SELECT account_id FROM pieces WHERE id = ?", (fresh,)).fetchone()
            if taken is not None:
                if taken["account_id"] != device.account_id:
                    raise HTTPException(409, "That id is taken.")
                return answer
            edited = {key: value for key, value in json.loads(piece["edited_json"] or "{}").items()
                      if key not in ("part", "instrument", "movements") and not several}
            duplicate._copy(db, "pieces", "id = ?", (piece_id,), lambda _: {
                "id": fresh, "title": title_of(piece["title"], paper, name, several), "created": now, "current_version_id": None,
                "part": "", "instrument": "", "movements_json": "[]", "read_json": "{}", "edited_json": json.dumps(edited),
                **({key: "" for key in ("subtitle", "composer", "arranger", "lyricist")} if several else {})})
            for one in kept:
                db.execute("INSERT INTO uploads (piece_id, position, sha, filename, media_type) VALUES (?,?,?,?,?)",
                           (fresh, one["position"], one["sha"], one["filename"], one["media_type"]))
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (version, fresh, None, now, json.dumps(provenance),
                       store.put_blob(music), store.put_blob(json.dumps(own).encode()), None))
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?", (version, fresh))
            for key, data in others.items():
                db.execute("INSERT INTO version_files VALUES (?,?,?)", (version, key, store.put_blob(data)))
            details.sync(db, fresh, music, own)
            duplicate._copy(db, "doubt_reviews", "version_id = ?", (row["id"],), lambda one: {
                "version_id": version, "doubt_index": came[one["doubt_index"]]} if one["doubt_index"] in came else None)

            def bars(one) -> dict | None:
                """Said of some of its bars, or of all there are."""
                if one["part"] is not None and one["part"] not in paper.parts:
                    return None
                first, last = one["first"], one["last"]
                if first is None or last is None:
                    return {}
                first, last = max(first, paper.first), min(last, paper.end - 1)
                return {"first": first - paper.first, "last": last - paper.first} if first <= last else None
            duplicate._copy(db, "feedback_proofread", "version_id = ? ORDER BY at", (row["id"],), lambda one: (
                None if (said := bars(one)) is None else {"id": Store.new_id(), "version_id": version, **said}))

            def remark(one) -> dict | None:
                if one["version_id"] != row["id"] or one["part"] is not None and one["part"] not in paper.parts:
                    return None
                if one["part"] is None and one["page"] is not None and one["page"] not in numbered:
                    return None
                return {"id": Store.new_id(), "piece_id": fresh, "version_id": version,
                        "page": numbered.get(one["page"], one["page"]),
                        "measure": None if one["measure"] is None else max(one["measure"] - paper.first, 0)}
            duplicate._copy(db, "feedback_remarks", "piece_id = ?", (piece_id,), remark)
            duplicate._copy(db, "viewer_settings", "scope = 'piece' AND target = ?", (piece_id,), lambda _: {"target": fresh, "updated": now})
            for one, got in moved:
                key = Store.new_id()
                for end in ("anchor", "to"):
                    if isinstance(got.get(end), dict) and got[end]["surface"] == "score":
                        got[end]["version"] = version
                db.execute("INSERT INTO annotations (id, piece_id, account_id, surface, version_id, layer, body_json, device_id, created) "
                           "VALUES (?,?,?,?,?,?,?,?,?)", (key, fresh, one["account_id"], one["surface"], version if one["version_id"] else None,
                                                          one["layer"], json.dumps({**got, "id": key}), one["device_id"], one["created"]))
                db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) VALUES (?,?,?,?)", (fresh, key, "add", now))
            events.mark_filled(db, fresh)
            events.record(db, fresh, device.id, "piece", f"Split from {piece['title']}: its music, its pages of the original, "
                          "its doubts and its markings", version)
        drawings.ahead(version)
        return answer
