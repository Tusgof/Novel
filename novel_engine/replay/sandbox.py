"""Build a throwaway copy of the files one replay needs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import io
from pathlib import Path
import shutil
import subprocess
import tarfile


@dataclass(frozen=True)
class Sandbox:
    root: Path
    novel_root: Path
    config_path: Path
    inputs: str  # "worktree", or the commit the tracked files were restored from


def _git(data_root: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(data_root), *args], check=True, capture_output=True).stdout


def _git_paths(data_root: Path, *args: str) -> list[str]:
    return [path for path in _git(data_root, *args).decode("utf-8").split("\0") if path]


def _copy(source: Path, target: Path) -> None:
    """Copy a file or folder as real files; a missing source is left out."""
    if source.is_dir():
        shutil.copytree(source, target)
    elif source.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _restore(data_root: Path, commit: str, folders: list[str], dest: Path) -> None:
    """Fill the folders with the commit's tracked files plus today's untracked ones."""
    for path in _git_paths(data_root, "ls-files", "--others", "-z", "--", *folders):
        _copy(data_root / path, dest / path)
    # git archive refuses a path the commit does not have.
    present = _git_paths(data_root, "ls-tree", "--name-only", "-z", commit, "--", *folders)
    if present:
        archive = _git(data_root, "archive", "--format=tar", commit, "--", *present)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(dest, filter="data")


def build_sandbox(
    *,
    data_root: Path,
    code_root: Path,
    novel_folder: str,
    chapter_ids: list[str],
    dest: Path,
    tracked_at: str | None = None,
) -> Sandbox:
    """Copy one novel and the shared files into ``dest``, which must not exist yet.

    Novel files and shared prompts come from ``data_root``, scripts and
    ``00_Config`` from ``code_root``. Files that are missing are left out.
    """
    dest = dest.resolve()  # the engine reports resolved paths
    dest.mkdir(parents=True)
    for script in code_root.glob("scripts/*.py"):
        _copy(script, dest / "scripts" / script.name)
    _copy(code_root / "00_Config", dest / "00_Config")

    folders = [f"{novel_folder}/{name}" for name in (".system", "01_Glossary", "prompts")] + ["prompts/lean"]
    if tracked_at is None:
        for folder in folders:
            _copy(data_root / folder, dest / folder)
    else:
        _restore(data_root, tracked_at, folders, dest)

    present_day = ["RESEARCH_PROFILE.yaml", "NOVEL_PROFILE.yaml"]
    for chapter_id in chapter_ids:
        present_day += [f"03_Raw/{chapter_id}", f"04_Work/{chapter_id}/title.json"]
    novel_root = dest / novel_folder
    for path in present_day:
        _copy(data_root / novel_folder / path, novel_root / path)
    return Sandbox(
        root=dest,
        novel_root=novel_root,
        config_path=novel_root / ".system" / "config.yaml",
        inputs=tracked_at or "worktree",
    )


def commit_before(data_root: Path, iso_time: str) -> str | None:
    """Return the last commit on HEAD made at or before the time, or None when there is none."""
    seconds = int(datetime.fromisoformat(iso_time).timestamp())
    try:
        found = _git(data_root, "rev-list", "-1", f"--before=@{seconds} +0000", "HEAD")
    except subprocess.CalledProcessError:  # not a repository, or no commit yet
        return None
    return found.decode("ascii").strip() or None
