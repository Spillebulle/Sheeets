"""What a running server is told by its environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Settings:
    data: Path
    max_upload_bytes: int = 200 * 2**20
    # A whole library from another app (`importer`): written to disk as it
    # arrives, never held in memory.
    max_import_bytes: int = 8 * 2**30
    # An account's sample libraries (`sounds`), each file counted once.
    sounds_bytes: int = 20 * 10**9
    # The app's own sounds (`builtin_sounds`), lossless: 1-2 GB a set.
    builtin_sounds_bytes: int = 5 * 10**9
    max_pages: int = 300
    lease_seconds: int = 600
    busy_seconds: float = 30
    # How many processes draw scores (`render.draw_apart`).  0: the server
    # itself does, and answers nothing else meanwhile.
    draw_processes: int = 0
    # How many processes lay whole versions out and work out other long
    # answers (`render.lay_out_apart`).  0: the server itself does the work
    # around the engraver, holding Python's lock meanwhile.
    layout_processes: int = 0
    # A consistent copy of the database every so many hours, into
    # <data>/snapshots (`snapshot.every`); 0: none.  The nightly backup copies
    # files, and a database copied while it is written can come back torn.
    snapshot_hours: float = 0

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            data=Path(env.get("SHEEETS_DATA", "sheeets-data")),
            max_upload_bytes=int(env.get("SHEEETS_MAX_UPLOAD_MB", "200")) * 2**20,
            max_import_bytes=int(env.get("SHEEETS_MAX_IMPORT_MB", "8192")) * 2**20,
            sounds_bytes=int(env.get("SHEEETS_SOUNDS_GB", "20")) * 10**9,
            builtin_sounds_bytes=int(env.get("SHEEETS_BUILTIN_SOUNDS_GB", "5")) * 10**9,
            max_pages=int(env.get("SHEEETS_MAX_PAGES", "300")),
            lease_seconds=int(env.get("SHEEETS_LEASE_SECONDS", "600")),
            draw_processes=int(env.get("SHEEETS_DRAW_PROCESSES", "3")),
            layout_processes=int(env.get("SHEEETS_LAYOUT_PROCESSES", "2")),
            snapshot_hours=float(env.get("SHEEETS_SNAPSHOT_HOURS", "6")),
        )
