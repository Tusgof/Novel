from __future__ import annotations

from pathlib import Path


def chapter_dir(base: Path, chapter_id: str) -> Path:
    return base / chapter_id
