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

OLD = re.compile(r"\b(scans?|scanned|the page|the PDF|the (uploaded )?file|whole file|its file|(the )?transcription|the result)\b", re.I)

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
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, (ast.Constant, ast.JoinedStr, ast.BinOp)):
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


#: A module whose source holds one of these writes doubts, notices or warnings,
#: and every string in it is read (`module_texts`), not only the ones
#: `shown_texts` can tell are shown: texts reach a doubt through helper
#: calls, locals built in pieces and lists, which no rule can follow.
WRITES_SHOWN = re.compile(r"Doubt\(|\"detail\"|detail=|\.detail\b|\"resolved\"|resolved=|Refused\(|HTTPException\(|"
                          r"warnings\.append\(|\"suggestions\"|suggestions=")

#: Modules that write no doubt themselves but return lines a caller makes into
#: one, or into a report warning the app shows, each with where it goes.
FEEDS_SHOWN: dict[str, str] = {
    "reconcile.py": "each line `reconcile` returns is a bar-count doubt (transcribe.py, BAR_COUNT)",
    "recognize/movements.py": "its joining notes are report warnings (transcribe.py)",
    "engrave.py": "the engraver's complaints are `preview:` warnings (transcribe.py)",
    "score_xml.py": "its repairs and checks are structural-repair doubts and warnings (transcribe.py)",
    "barnum.py": "the printed numbers' notes go into reconcile's lines",
}

#: Calls whose strings are not shown in the app, each with why.
NOT_SHOWN_CALLS: dict[str, str] = {
    "print": "the command line's own output, not the app",
    "add_argument": "command-line help",
    "add_parser": "command-line help",
    "ArgumentParser": "command-line help",
    "compile": "a regular expression: what is read, not what is said",
    "search": "a regular expression",
    "match": "a regular expression",
    "fullmatch": "a regular expression",
    "findall": "a regular expression",
    "finditer": "a regular expression",
    "sub": "a regular expression",
    "split": "a regular expression or a separator",
    "startswith": "a reader of stored text: it must keep the words a stored doubt has",
    "endswith": "a reader of stored text",
    "debug": "the server's log", "info": "the server's log", "warning": "the server's log",
    "error": "the server's log", "exception": "the server's log",
    "findtext": "a MusicXML path", "find": "a MusicXML path", "findall_": "a MusicXML path", "iter": "a MusicXML path",
}


def _docstrings(tree: ast.AST) -> set[int]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def module_texts(source: str, filename: str) -> list[tuple[int, str]]:
    """Every string in a module that writes shown texts, but docstrings, the
    calls in `NOT_SHOWN_CALLS`, the progress lines (`say(...)`, unless the module
    defines its own `say`: `server/progress.py` reads them and
    `tests/test_server_progress.py` pins them), the strings a comparison
    holds (`"..." in d.detail`, `== "..."`: readers of stored doubts must keep
    the old words), keys and subscripts."""
    if not WRITES_SHOWN.search(source) and Path(filename).as_posix().split("src/sheeets/")[-1] not in FEEDS_SHOWN:
        return []
    tree = ast.parse(source, filename)
    skip = _docstrings(tree)

    def hide(node: ast.AST) -> None:
        for n in ast.walk(node):
            skip.add(id(n))

    # `say` is the progress line everywhere but inside a function that defines
    # its own (`frame.py`'s and `two_engines.py`'s write doubts), where it is read.
    def progress_lines(node: ast.AST, own: bool) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            own = own or any(isinstance(n, ast.FunctionDef) and n.name == "say" for n in node.body)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "say" and not own:
            hide(node)
        for child in ast.iter_child_nodes(node):
            progress_lines(child, own)

    progress_lines(tree, False)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if _name(node.func) in NOT_SHOWN_CALLS:
                hide(node)
            for k in node.keywords:
                if k.arg == "help":
                    hide(k.value)
        elif isinstance(node, ast.Compare):
            hide(node)
        elif isinstance(node, ast.Subscript):
            hide(node.slice)
        elif isinstance(node, ast.Dict):
            for k in node.keys:
                if k is not None:
                    hide(k)
    out: list[tuple[int, str]] = []
    seen: set[int] = set(skip)
    for node in ast.walk(tree):
        if isinstance(node, (ast.JoinedStr, ast.Constant)) and id(node) not in seen:
            _texts(node, seen, out)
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


def test_every_string_of_a_module_that_writes_doubts_is_read_but_progress_help_and_readers():
    src = (
        'def check(tree, say):\n'
        '    """The file, said in a docstring."""\n'
        '    why = "the file had none"\n'
        '    say("page 1 read (the page)")\n'
        '    if "the file has" in d.detail:\n'
        '        raise Refused("The file has no such bar.")\n'
        '    found.append({"detail": f"{why}; written"})\n'
        'parser.add_argument("--x", help="the page to read")\n'
    )
    assert [t for _, t in module_texts(src, "x.py")] == ["the file had none", "The file has no such bar.", "{}; written"]
    assert module_texts('print("the file")', "x.py") == []          # writes no doubt: not read


def test_a_function_s_own_say_writes_a_doubt_and_is_read():
    src = 'def frame(found):\n    def say(kind, detail):\n        found.append({"detail": detail})\n    say("k", "the file had 3/4")\n'
    assert [t for _, t in module_texts(src, "x.py")] == ["the file had 3/4"]


def test_no_doubt_text_or_server_notice_uses_an_old_name():
    paths = [p for p in (ROOT / "src" / "sheeets").rglob("*.py") if "web" not in p.parts]
    paths.append(ROOT / "app" / "src" / "desk" / "boot.py")
    found = []
    for p in paths:
        source, name = p.read_text(encoding="utf-8"), str(p.relative_to(ROOT))
        for line, text in sorted({*shown_texts(source, name), *module_texts(source, name)}):
            if old_words(text):
                found.append(f"{p.relative_to(ROOT).as_posix()}:{line} {text}")
    assert found == []


def _writes(module: str) -> list[str]:
    """Every text `module` can write, each as a pattern: its holes match anything."""
    source = (ROOT / "src" / "sheeets" / module).read_text(encoding="utf-8")
    seen: set[int] = set()
    out: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.JoinedStr, ast.Constant)):
            _texts(node, seen, out)
    return [".+?".join(re.escape(part) for part in text.split("{}")) for _, text in out if text.strip()]


#: Code that reads a doubt's words, the module that writes them, and a text
#: of the shape it reads.  Each reader is the reader module's own pattern or
#: words, imported (`_reader`), so a reader changed or reverted is tested as
#: it stands.  The text must be one the writer can write (a string of the
#: writer, holes and all, covers the words read) and one the reader reads.  A
#: renamed word that breaks a reader fails here, as `drawn.letters_all_in`
#: did once: it kept "(the page has:" after `transcribe` began to write
#: "(the original has:".
READERS = [
    ("drawn.LETTERS_NAMED", "transcribe.py", "2 rehearsal mark(s) could not be placed (the original has: A B)"),
    ("dropped_bars.SHORT", "missing_bars.py",
     "copisteria's file holds 3 bars from page 1, and its own detections show 5 on the original (x): "
     "about 2 bars of this page may be missing from the reading"),
    ("drawn_bars.TIME_SAID", "two_engines.py", "the reading has a 3/4 time signature here; the original prints 4/4"),
    ("two_engines.MARKS_DRAWN", "drawn.py",
     "rehearsal mark(s) F G are drawn on this page over a place the reading has no known bar for "
     "(a bar may be missing there); not written"),
    ("drawn_whole.CLEF_MOVED", "drawn_notes.py",
     "the original draws a bass clef in the middle of the line, for bar 3, and the reading has them under the "
     "treble clef; the notes of bar 3 could not be held against the heads drawn, so nothing was changed"),
    ("confirm._OF_NOTES", "witness.py", "copisteria's reading of the original has different notes here from what it wrote"),
    ("confirm._BARS", "two_engines.py", "this file has 4 bars of rest here where the reading at audiveris has a bar's rest"),
    ("dropped_bars.SECOND_HAS", "two_engines.py", "the reading at audiveris has 1 bar(s) just before this one that this file does not: x"),
    ("dropped_bars.NOT_HERE", "two_engines.py", "the reading at audiveris has 1 bar(s) just before this one that this file does not: x"),
    ("two_engines.STAVES_COUNTED", "two_engines.py", "the two engines found 2 and 3 staves"),
    ("drawn.NOT_WRITTEN", "drawn.py", "write in the rehearsal letter(s) C"),
    ("server.offers._REPEAT", "repeat_signs.py", "repeat the previous bar (bar 12): a bar-repeat sign"),
]


def _reader(name: str) -> re.Pattern:
    """The reader `module.NAME` as it stands: a pattern, or words it starts with or holds."""
    import importlib

    module, _, attr = name.rpartition(".")
    found = getattr(importlib.import_module(f"sheeets.{module}"), attr)
    return found if isinstance(found, re.Pattern) else re.compile(re.escape(found))


def test_every_reader_of_a_doubt_s_words_reads_what_its_writer_writes():
    for reader, writer, text in READERS:
        read = _reader(reader).search(text)
        assert read, f"{reader} does not read the example given for it"
        # Some one string of the writer must hold the words the reader looks for.
        written = [m for w in _writes(writer) for m in [re.search(w, text)] if m]
        assert any(m.start() <= read.start() and read.end() <= m.end() for m in written), \
            f"{writer} writes nothing {reader} reads: {text!r}"
