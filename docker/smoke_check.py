"""Whether the image's test run passed, read from pytest's own report and not from its words.

    python smoke_check.py <junit xml written by pytest> <pytest's exit code>

Exits 0 only when pytest exited 0, wrote its report, ran at least one test,
and none failed, erred or was skipped.  A missing report is a failure: the
first smoke script printed "all checks passed" after pytest had failed to
install, and a later one read past five skipped tests in every image.
Nothing may be skipped in the image: everything a test can want is in it, so a
skip is something missing.
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def verdict(report: str | None, exit_code: int) -> tuple[bool, str]:
    """(passed, what to print) for pytest's junit report text and its exit code."""
    if report is None:
        return False, f"FAILED: pytest wrote no report (exit {exit_code}); no test is known to have run"
    try:
        root = ET.fromstring(report)
    except ET.ParseError as error:
        return False, f"FAILED: pytest's report cannot be read ({error}); exit {exit_code}"
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    if not suites:
        return False, f"FAILED: pytest's report holds no test suite; exit {exit_code}"
    count = {key: sum(int(s.get(key, 0)) for s in suites) for key in ("tests", "failures", "errors", "skipped")}
    cases = [case for s in suites for case in s.iter("testcase")]
    skipped = [f"{case.get('classname')}::{case.get('name')}: {(case.find('skipped').get('message') or '').strip()}"
               for case in cases if case.find("skipped") is not None]
    problems = []
    if exit_code != 0:
        problems.append(f"pytest exited {exit_code}")
    if count["tests"] == 0 or not cases:
        problems.append("no test ran")
    if count["failures"] or count["errors"]:
        problems.append(f"{count['failures']} failed, {count['errors']} errors")
    if count["skipped"] or skipped:
        problems.append(f"{max(count['skipped'], len(skipped))} skipped (the image lacks something they need)")
    if problems:
        lines = [f"FAILED: unit tests: {'; '.join(problems)}"] + [f"  SKIPPED {s}" for s in skipped]
        return False, "\n".join(lines)
    return True, f"unit tests: {count['tests']} run, all passed, none skipped"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.exit(__doc__)
    path, code = Path(argv[0]), int(argv[1])
    ok, message = verdict(path.read_text(encoding="utf-8") if path.is_file() else None, code)
    print(message, flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
