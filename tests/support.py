"""Shared helpers for the novel_engine tests."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIGS = (
    "Deep Sea Embers/.system/config.yaml",
    "Horror Game Developers/.system/config.yaml",
    "Infinite Regressor Stories/.system/config.yaml",
    "One Hit Kill Swordmaster/.system/config.yaml",
    "Re Zero Watching Him Die Again and Again/.system/config.yaml",
    "Ten Day Ultimatum/.system/config.yaml",
)


def snapshot(root: Path, *, skip: Path | None = None) -> dict[str, tuple[int, int]]:
    """Return the size and mtime of every file under root, leaving out the ``skip`` subtree.

    An empty directory is listed too, with a slash after its name and zeros.
    """
    files: dict[str, tuple[int, int]] = {}
    for directory, names, filenames in os.walk(root):
        if not names and not filenames:
            files[f"{Path(directory).relative_to(root).as_posix()}/"] = (0, 0)
        names[:] = [name for name in names if Path(directory, name) != skip]
        for filename in filenames:
            path = Path(directory, filename)
            if path == skip:
                continue
            stat = path.lstat()
            files[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return files


def tree_digest(root: Path) -> dict[str, str]:
    """Return the SHA-256 of every file under root."""
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}
