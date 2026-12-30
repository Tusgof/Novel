"""Locate the code checkout and the shared folders beside a novel."""

from __future__ import annotations

from pathlib import Path


CODE_ROOT = Path(__file__).resolve().parents[1]  # the folder that holds novel_engine/


def shared_prompts_dir() -> Path:
    # Read CODE_ROOT on every call: a replay points it at its sandbox.
    return CODE_ROOT / "prompts" / "lean"


def find_repo_root(novel_root: Path) -> Path:
    """Return the nearest of the two folders above the novel that has scripts/, else its parent."""
    for candidate in (novel_root.parent, novel_root.parent.parent):
        if (candidate / "scripts").is_dir():
            return candidate
    return novel_root.parent
