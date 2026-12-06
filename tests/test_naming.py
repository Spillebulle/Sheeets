"""Two names, everywhere: the original and the reading.

What the owner uploaded is *the original*; what Sheeets read from it is *the
reading* (root CLAUDE.md, "Two names: the original and the reading"). This
guard reads every doubt text and server notice the app can show and fails on
an old name for either. `app/src/lib/naming.test.ts` is the same guard over
the app. Internal names (`scan`, `musicxml`, `file`, data keys) are not read:
only the strings a person sees are.

Stored sidecars are not rewritten: a piece read before this shows its doubts
in the old words until it is read again.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OLD = re.compile(r"\b(scans?|scanned|the page|the PDF|the (uploaded )?file|(the )?transcription|the result)\b", re.I)

ALLOWED: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bpage turns?\b", re.I), "a page of music is turned; it is not the original"),
    (re.compile(r"\b(turns?|turning) the page\b", re.I), "turning a page of music"),
    (re.compile(r"\bthe downloaded file\b", re.I), "a file the app downloads, not the reading"),
]

SHOWN_KEYWORDS = {"detail", "resolved", "suggestion", "suggestions", "message", "reason", "warnings"}
SHOWN_ATTRIBUTES = {"detail", "resolved", "suggestions"}


def _name(func: ast.expr) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _texts(node: ast.AST, seen: set[int], out: list[tuple[int, str]], consts: dict[str, ast.expr] | None = None) -> None:
    """Every string constant under `node`; an f-string as one text, its holes as "{}".

    A name that is a module-level string (`resolved=PUT_IN`) is read as that string.
    """
    if id(node) in seen:
        return
    seen.add(id(node))
    if isinstance(node, ast.Name) and consts and node.id in consts:
        _texts(consts[node.id], seen, out, consts)
        return
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value)
                seen.add(id(v))
            else:
                parts.append("{}")
                _texts(v, seen, out, consts)
        out.append((node.lineno, "".join(parts)))
        return
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        out.append((node.lineno, node.value))
        return
    for child in ast.iter_child_nodes(node):
        _texts(child, seen, out, consts)


def shown_texts(source: str, filename: str) -> list[tuple[int, str]]:
    """The strings in `source` that reach a person: doubt texts and server notices.

    Inside calls whose name holds "doubt"; the keywords detail, resolved,
    suggestion(s), message and reason of any call; what is assigned to
    `.detail`, `.resolved` or `.suggestions` (or to a plain name `detail`,
    `resolved`, `suggestion(s)` or `reason`, which is how a text built in two
    steps reaches its doubt); the values of the keys "detail", "resolved"
    and "suggestion(s)" in a dict (a doubt written as fields), and a report's
    "warnings"; the values of a module-level `SAID` or `LABELS` (the words on
    a choice's card); and `HTTPException(...)` and `ValueError(...)` under
    `server/`, which the app shows as notices. A name in
    any of these that is a module-level string is read as that string.
    """
    tree = ast.parse(source, filename)
    server = "server" in Path(filename).parts
    seen: set[int] = set()
    out: list[tuple[int, str]] = []
    consts: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)                 and isinstance(node.value, (ast.Constant, ast.JoinedStr, ast.BinOp)):
            consts[node.targets[0].id] = node.value
    walk = lambda n: _texts(n, seen, out, consts)  # noqa: E731
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id in ("SAID", "LABELS") for t in targets) and isinstance(node.value, ast.Dict):
                for v in node.value.values:
                    walk(v)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _name(node.func)
            if re.search("doubt", name, re.I) or (server and name in ("HTTPException", "ValueError")):
                for a in [*node.args, *(k.value for k in node.keywords)]:
                    walk(a)
            for k in node.keywords:
                if k.arg in SHOWN_KEYWORDS:
                    walk(k.value)
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value in SHOWN_KEYWORDS - {"message", "reason"}:
                    walk(v)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is not None and any(
                (isinstance(t, ast.Attribute) and t.attr in SHOWN_ATTRIBUTES)
                or (isinstance(t, ast.Name) and t.id in SHOWN_KEYWORDS - {"message"})
                for t in targets
            ):
                walk(node.value)
    # As in the app's guard: a text is shown when it holds a space or starts
    # with a capital; a kind such as "missing-bars" or a key such as "scan" is not.
    return sorted((line, t) for line, t in out if " " in t.strip() or t[:1].isupper())


def old_words(text: str) -> list[str]:
    """The old names in `text` that no allow-list entry covers."""
    for pattern, _why in ALLOWED:
        text = pattern.sub(lambda m: "_" * len(m.group(0)), text)
    return [m.group(0) for m in OLD.finditer(text)]


def test_the_guard_sees_a_doubt_text_written_in_an_f_string():
    assert [t for _, t in shown_texts('Doubt("x", f"the file has {n} bars")', "x.py")] == ["the file has {} bars"]


def test_a_notice_from_the_server_is_read_and_an_internal_name_is_not():
    src = 'kind = "scan"\nraise HTTPException(404, "No such scan")\n'
    assert [t for _, t in shown_texts(src, "src/sheeets/server/app.py")] == ["No such scan"]
    assert shown_texts(src, "src/sheeets/two_engines.py") == []


def test_a_doubt_written_as_fields_and_a_constant_it_names_are_read():
    src = 'PUT_IN = "put in from the scan"\nfound.append({"kind": "x", "detail": "the file has it", "resolved": PUT_IN})\n'
    assert [t for _, t in shown_texts(src, "x.py")] == ["put in from the scan", "the file has it"]


def test_a_page_of_music_is_not_the_original():
    assert old_words("the next page turn") == []
    assert old_words("Bar 509: the file has E sharp") == ["the file"]


def test_no_doubt_text_or_server_notice_uses_an_old_name():
    paths = [*(ROOT / "src" / "sheeets").rglob("*.py"), ROOT / "app" / "src" / "desk" / "boot.py"]
    found = [
        f"{p.relative_to(ROOT).as_posix()}:{line} {text}"
        for p in paths
        for line, text in shown_texts(p.read_text(encoding="utf-8"), str(p.relative_to(ROOT)))
        if old_words(text)
    ]
    assert found == []
