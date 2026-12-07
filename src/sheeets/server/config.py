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
    max_pages: int = 300
    lease_seconds: int = 600
    busy_seconds: float = 30
    # How many processes draw scores (`render.draw_apart`).  0: the server
    # itself does, and answers nothing else meanwhile.
    draw_processes: int = 0

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            data=Path(env.get("SHEEETS_DATA", "sheeets-data")),
            max_upload_bytes=int(env.get("SHEEETS_MAX_UPLOAD_MB", "200")) * 2**20,
            max_import_bytes=int(env.get("SHEEETS_MAX_IMPORT_MB", "8192")) * 2**20,
            max_pages=int(env.get("SHEEETS_MAX_PAGES", "300")),
            lease_seconds=int(env.get("SHEEETS_LEASE_SECONDS", "600")),
            draw_processes=int(env.get("SHEEETS_DRAW_PROCESSES", "3")),
        )
