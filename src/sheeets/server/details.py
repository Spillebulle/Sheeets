"""A piece's details in the library: title, names, instrument, movements.

The file is where these are kept (`sheeets.front_matter` says in which
elements); the columns on `pieces` are the library's copy of them, so that a
list of a hundred pieces can be shown, searched and sorted without opening a
hundred files.  This module keeps the two in step and holds the three rules:

*   **A reading fills what nobody has set.**  When a version arrives from the
    engines its subtitle, composer, arranger, lyricist and instrument go into
    the columns.  The title does not: a piece is named from its file name
    when it is uploaded, and what the page prints is *offered* (`read`), not
    put over a name a person may have chosen.
*   **What a person set stays.**  A field a person has edited (`edited`) is
    never overwritten by a later reading; the new reading's file is given the
    person's value instead, and says so in a doubt.
*   **An edit to a detail is an edit**: it makes a version through
    `sheeets.edits` like a changed note, so it is recorded and is feedback.

Wiring, like the rest of the server.
"""

from __future__ import annotations

import json
from typing import Iterable
from xml.etree import ElementTree as ET

from .. import front_matter
from ..review import order as reading_order

# field of `front_matter` -> column of `pieces`
COLUMNS = {"subtitle": "subtitle", "composer": "composer", "arranger": "arranger",
           "lyricist": "lyricist", "part": "instrument"}
# what a person can set through the library, by the name the API uses
API_FIELDS = {"title": "title", "subtitle": "subtitle", "composer": "composer",
              "arranger": "arranger", "lyricist": "lyricist", "instrument": "part"}


def _loads(text, default):
    try:
        found = json.loads(text) if text else default
    except ValueError:
        return default
    return found if isinstance(found, type(default)) else default


def of_row(row) -> dict:
    """What the API says of a piece's details, from its row."""
    keys = row.keys()
    edited = _loads(row["edited_json"], {}) if "edited_json" in keys else {}
    return {
        "subtitle": row["subtitle"] if "subtitle" in keys else "",
        "composer": row["composer"] if "composer" in keys else "",
        "arranger": row["arranger"] if "arranger" in keys else "",
        "lyricist": row["lyricist"] if "lyricist" in keys else "",
        "instrument": row["instrument"] if "instrument" in keys else "",
        "movements": _loads(row["movements_json"], []) if "movements_json" in keys else [],
        # what the page (or an imported file) says, whether or not it is used
        "read": _loads(row["read_json"], {}) if "read_json" in keys else {},
        "edited": sorted(k for k, v in edited.items() if v),
    }


def named(row) -> bool:
    """A person chose this piece's title (it is not just its file's name)."""
    return bool(_loads(row["edited_json"], {}).get("title"))


def read_from(tree: ET.ElementTree, report: dict | None) -> dict:
    """What was read: the sidecar's fields first (written or only offered),
    then whatever else the file states."""
    out = dict(front_matter.fields(tree))
    block = (report or {}).get("front_matter") or {}
    for role, entry in (block.get("fields") or {}).items():
        if isinstance(entry, dict) and entry.get("text") and role in front_matter.FIELDS:
            out[role] = entry.get("name") or entry["text"]
    return {role: out[role] for role in front_matter.FIELDS if out.get(role)}


def keep_persons(row, music: bytes, report: bytes) -> tuple[bytes, bytes]:
    """A new reading of a piece whose details a person has set: their values
    are put into the new file, and each one that differed is said."""
    edited = _loads(row["edited_json"], {})
    if not any(edited.values()):
        return music, report
    tree = ET.ElementTree(ET.fromstring(music))
    data = json.loads(report)
    stated = front_matter.fields(tree)
    added: list[dict] = []
    changed = False

    def say(detail: str, resolved: str = "kept as you set it", suggestions=()) -> None:
        added.append({"kind": front_matter.FRONT, "detail": detail, "page": None, "part": None,
                      "staff": None, "measure": None, "number": None,
                      "suggestions": list(suggestions), "resolved": resolved})

    for name, role in API_FIELDS.items():
        if not edited.get(role):
            continue
        mine = row["title"] if role == "title" else row[COLUMNS[role]]
        if role == "title" and not stated.get("title"):
            continue    # the worker was given the title; a file with none is left as sent
        if stated.get(role, "") != mine:
            front_matter.set_field(tree, role, mine)
            changed = True
            was = stated.get(role, "")
            if was:     # where the reading had nothing there is nothing to say
                say(f"the {name} is kept as you set it, “{mine}”; this reading had “{was}”")
    count = edited.get("movements")
    if count:
        mine = _loads(row["movements_json"], [])
        part = tree.getroot().find("part")
        bars = len(part.findall("measure")) if part is not None else 0
        theirs = front_matter.movements(tree)
        same = [(m["measure"], m["title"]) for m in mine] == \
            [(m["measure"], m["title"]) for m in theirs]
        if same:
            pass
        elif bars == count:
            for movement in theirs:
                front_matter.remove_movement(tree, movement["measure"])
            for movement in mine:
                front_matter.set_movement(tree, int(movement["measure"]),
                                          movement.get("number", ""), movement.get("title", ""))
            changed = True
            say("the movements start where you marked them, not where this reading did")
        else:
            said = ", ".join(f"bar index {m['measure'] + 1}"
                             + (f" (“{m['title']}”)" if m.get("title") else "")
                             for m in mine) or "nowhere"
            say(f"you had marked the movements' starts at {said}, in a version of {count} "
                f"bars; this reading has {bars}, so its own marks are kept", resolved="",
                suggestions=["check where each movement starts"])
    if changed:
        music = ET.tostring(tree.getroot(), encoding="UTF-8", xml_declaration=True)
    if added:
        data["doubts"] = [*data.get("doubts", []), *added]
        data["review_order"] = reading_order(data["doubts"])
        report = json.dumps(data).encode()
    return music, report


def sync(db, piece_id: str, music: bytes, report: dict | None = None,
         person: Iterable[str] = ()) -> None:
    """Bring the piece's columns in step with a version's file.

    `report` is the version's sidecar when the version is a reading or an
    import (what it says was read is then what is offered); `person` names
    the fields (`front_matter` roles, and "movements") a person has just set.
    """
    row = db.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
    if row is None:
        return
    tree = ET.ElementTree(ET.fromstring(music))
    stated = front_matter.fields(tree)
    edited = _loads(row["edited_json"], {})
    person = set(person)
    part = tree.getroot().find("part")
    bars = len(part.findall("measure")) if part is not None else 1
    for role in person:
        edited[role] = bars if role == "movements" else True
    if edited.get("movements") and report is None:
        edited["movements"] = bars     # an edit put bars in or took them out
    sets: dict[str, str] = {}
    for role, column in COLUMNS.items():
        if role in person or not edited.get(role):
            sets[column] = stated.get(role, "")
    if "title" in person and stated.get("title"):
        sets["title"] = stated["title"]
    sets["movements_json"] = json.dumps(front_matter.movements(tree))
    if report is not None:
        sets["read_json"] = json.dumps(read_from(tree, report))
    sets["edited_json"] = json.dumps(edited)
    db.execute(f"UPDATE pieces SET {', '.join(f'{c} = ?' for c in sets)} WHERE id = ?",
               (*sets.values(), piece_id))


# What a titles-only reading looks for, by role, as the history says it.
SAID = {"title": "title", "subtitle": "subtitle", "composer": "composer",
        "arranger": "arranger", "lyricist": "lyricist", "part": "instrument"}


def front(db, piece_id: str, sure: dict[str, str], offered: dict[str, str],
          movements: list[dict]) -> None:
    """A titles-only reading (`front_read`, no music read): the same three
    rules as a reading.  What was surely read fills each column nobody set
    (never the title, which is offered as a reading's is); everything read,
    sure or not, is kept as what the page says, so the details offer it.
    Its movements are kept by page and line, with no bar, until a reading
    of the music places them; a piece that has a reading keeps its own."""
    row = db.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
    if row is None:
        return
    edited = _loads(row["edited_json"], {})
    clean = lambda found: {role: str(text).strip()[:300] for role, text in (found or {}).items()
                           if role in front_matter.FIELDS and str(text or "").strip()}
    sure, offered = clean(sure), clean(offered)
    sets: dict[str, str] = {}
    for role, column in COLUMNS.items():
        if sure.get(role) and not edited.get(role):
            sets[column] = sure[role]
    sets["read_json"] = json.dumps({**offered, **sure})
    if not row["current_version_id"]:
        kept = []
        for found in movements or []:
            if not isinstance(found, dict):
                continue
            kept.append({"measure": None, "page": found.get("page"), "system": found.get("system"),
                         "number": str(found.get("number") or "")[:40],
                         "title": str(found.get("title") or "")[:200]})
        sets["movements_json"] = json.dumps(kept)
    db.execute(f"UPDATE pieces SET {', '.join(f'{c} = ?' for c in sets)} WHERE id = ?",
               (*sets.values(), piece_id))


def mark_edited(db, piece_id: str, roles: Iterable[str]) -> None:
    row = db.execute("SELECT edited_json FROM pieces WHERE id = ?", (piece_id,)).fetchone()
    if row is None:
        return
    edited = _loads(row["edited_json"], {})
    edited.update({role: True for role in roles})
    db.execute("UPDATE pieces SET edited_json = ? WHERE id = ?", (json.dumps(edited), piece_id))


def ops_for(tree: ET.ElementTree, wanted: dict[str, str]) -> list[dict]:
    """The edits that make the file state `wanted` ({role: text})."""
    stated = front_matter.fields(tree)
    return [{"op": "front", "field": role, "text": text} for role, text in wanted.items()
            if stated.get(role, "") != text]


def touched(ops: list[dict]) -> set[str]:
    """Which details a list of edits sets: roles, and "movements"."""
    out = {op.get("field") for op in ops if op.get("op") == "front"}
    if any(op.get("op") == "movement" for op in ops):
        out.add("movements")
    return {role for role in out if role}
