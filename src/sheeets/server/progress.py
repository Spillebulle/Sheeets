"""`transcribe`'s progress lines, read as a stage and a count.

The engines report in sentences (`Progress = Callable[[str], None]`).  Rather
than change what they print, the server reads the few shapes that carry a
count; anything else only updates the last line shown.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict

_ENGINE = re.compile(r"^(first|second) engine: (.+)$")
_AGAIN = re.compile(r"^(\S+) once more, another way")
_READING = re.compile(r"^reading (\d+) page\(s\) with (\S+?)(?:, (\d+) ways each.*)?$")
_PAGE = re.compile(r"^\s*(?:page \d+ read \(|FAILED page \d+ \()")


@dataclass
class ProgressEvent:
    stage: str
    done: int | None
    total: int | None
    line: str

    def as_dict(self) -> dict:
        return asdict(self)


class Tracker:
    def __init__(self) -> None:
        self.event = ProgressEvent(stage="Starting", done=None, total=None, line="")

    def feed(self, line: str) -> ProgressEvent:
        text = line.strip()
        line = re.sub(r"^\s*again: ", "", line)    # the second time is counted as the first
        stage, done, total = self.event.stage, self.event.done, self.event.total
        if match := _ENGINE.match(text):
            verb = "Reading with" if match.group(1) == "first" else "Checking with"
            stage, done, total = f"{verb} {match.group(2)}", None, None
        elif match := _AGAIN.match(text):
            stage, done, total = f"Reading a second time with {match.group(1)}", None, None
        elif match := _READING.match(line.strip()):
            total = int(match.group(1)) * int(match.group(3) or 1)
            done = 0
            if stage == "Starting":
                stage = f"Reading with {match.group(2)}"
        elif _PAGE.match(line) and total is not None:
            done = min((done or 0) + 1, total)
        self.event = ProgressEvent(stage=stage, done=done, total=total, line=text)
        return self.event
