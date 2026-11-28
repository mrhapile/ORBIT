"""Runtime configuration with explicit paths."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    snapshot: Path
    web_dist: Path

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            snapshot=Path(os.environ.get("CONTINUUM_SNAPSHOT", "data/snapshots/continuum.sqlite")),
            web_dist=Path(os.environ.get("CONTINUUM_WEB_DIST", "apps/web/dist")),
        )
