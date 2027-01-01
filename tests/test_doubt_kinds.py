"""Every kind of doubt the code can make is on one list, and the app has a
sentence for each.

Kinds are made in more than a dozen modules, as `Doubt(KIND, ...)` or as a
dict with a "kind", and the sentences are in `app/src/lib/doubts.ts`.  A list
kept by hand in the app's own test did not see nine new ones: each was shown
as "Something to check."  So the kinds are read out of the source here, held
against `tests/doubt_kinds.json`, and the app's test holds its sentences
against the same file.  (Two halves because neither test can have the other's
language: the Docker image runs this one and has no `app/`.)
"""

import ast
import importlib
import json
from pathlib import Path

import sheeets

ROOT = Path(sheeets.__file__).parent
LISTED = Path(__file__).with_name("doubt_kinds.json")


class Module:
    """One source file, and what an expression in it can be as a kind."""

    def __init__(self, path: Path):
        self.path = path
        self.tree = ast.parse(path.read_text(encoding="utf-8"))
        dotted = path.relative_to(ROOT.parent).with_suffix("").parts
        self.name = ".".join(dotted)
        self.around = {}
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                self.around[child] = node

    def function(self, node):
        while node is not None and not isinstance(node, (ast.FunctionDef, ast.Lambda)):
            node = self.around.get(node)
        return node

    def values(self, node, at, seen=()) -> set[str]:
        """The strings `node` can be where `at` stands; raises where that
        cannot be told from the source."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {node.value}
        if isinstance(node, ast.IfExp):
            return self.values(node.body, at, seen) | self.values(node.orelse, at, seen)
        if isinstance(node, ast.Name):
            inside = self.function(at)
            while inside is not None:
                found = self.assigned(node.id, inside, seen)
                if found:
                    return found
                inside = self.function(self.around.get(inside))
        if isinstance(node, (ast.Name, ast.Attribute)):
            value = importlib.import_module(self.name)
            first, *rest = ast.unparse(node).split(".")
            # (a module the function itself imports is not in its own module's names)
            value = getattr(value, first) if hasattr(value, first) or not rest else importlib.import_module(f"sheeets.{first}")
            for part in rest:
                value = getattr(value, part)
            if isinstance(value, str):
                return {value}
        raise AssertionError(f"{self.path.name}:{node.lineno}: cannot tell which kind of doubt "
                             f"`{ast.unparse(node)}` is; use a constant")

    def assigned(self, name, inside, seen) -> set[str]:
        """What a local name or a parameter of `inside` is given."""
        key = (name, inside)
        if key in seen:
            return set()
        seen = (*seen, key)
        out: set[str] = set()
        for node in ast.walk(inside):
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name
                                                    for t in node.targets):
                out |= self.values(node.value, node, seen)
            if isinstance(node, (ast.Assign, ast.For)):
                out |= self.unpacked(name, node, seen)
        if isinstance(inside, ast.FunctionDef):
            places = [a.arg for a in inside.args.args]
            if name in places:
                at = places.index(name)
                for call in ast.walk(self.tree):
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) \
                            and call.func.id == inside.name:
                        given = {k.arg: k.value for k in call.keywords}.get(
                            name, call.args[at] if at < len(call.args) else None)
                        if given is not None:
                            out |= self.values(given, call, seen)
        return out

    def unpacked(self, name, node, seen) -> set[str]:
        """`for kind, why in ((A, "x"), (B, "y")):` and `kind, why = A, "x"`."""
        target = node.target if isinstance(node, ast.For) else node.targets[0]
        if not isinstance(target, ast.Tuple):
            return set()
        at = next((i for i, t in enumerate(target.elts) if isinstance(t, ast.Name) and t.id == name), None)
        if at is None:
            return set()
        given = node.iter if isinstance(node, ast.For) else node.value
        rows = given.elts if isinstance(node, ast.For) and isinstance(given, (ast.Tuple, ast.List)) else [given]
        out: set[str] = set()
        for row in rows:
            if not isinstance(row, ast.Tuple) or at >= len(row.elts):
                raise AssertionError(f"{self.path.name}:{node.lineno}: cannot tell which kinds "
                                     f"`{name}` is; use constants")
            out |= self.values(row.elts[at], node, seen)
        return out

    def kinds(self) -> dict[str, str]:
        """{kind: where it is made}."""
        out: dict[str, str] = {}
        for node in ast.walk(self.tree):
            said = None
            if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == "Doubt":
                said = node.args[0] if node.args else next(
                    (k.value for k in node.keywords if k.arg == "kind"), None)
            elif isinstance(node, ast.Call):          # doubt.update(kind=..., detail=...)
                keys = {k.arg: k.value for k in node.keywords}
                if "kind" in keys and {"detail", "resolved"} & set(keys):
                    said = keys["kind"]
            elif isinstance(node, ast.Dict):
                keys = {k.value: v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant)}
                if "kind" in keys and {"detail", "resolved"} & set(keys):
                    said = keys["kind"]
            if said is not None:
                for kind in self.values(said, node):
                    out.setdefault(kind, f"{self.path.name}:{node.lineno}")
        return out


def made() -> dict[str, str]:
    out: dict[str, str] = {}
    for path in sorted(ROOT.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "Doubt(" in text or '"kind":' in text:
            for kind, where in Module(path).kinds().items():
                out.setdefault(kind, where)
    return out


def test_every_kind_of_doubt_the_code_makes_is_on_the_list_the_app_is_held_to():
    """A new kind: put it in `tests/doubt_kinds.json` and give it a sentence
    in `KINDS` in `app/src/lib/doubts.ts`."""
    found = made()
    assert len(found) > 30
    listed = json.loads(LISTED.read_text(encoding="utf-8"))
    missing = {kind: where for kind, where in found.items() if kind not in listed}
    assert missing == {}, "not in tests/doubt_kinds.json"
    assert sorted(set(listed) - set(found)) == [], "in tests/doubt_kinds.json and made nowhere"
    assert listed == sorted(listed)
