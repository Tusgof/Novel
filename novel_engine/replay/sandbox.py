"""Build a throwaway copy of the files one replay needs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile


CODE_FOLDERS = ("scripts", "00_Config")  # taken from the code root, never from the stored inputs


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


def _copy_code(code_root: Path, dest: Path) -> None:
    for script in code_root.glob("scripts/*.py"):
        _copy(script, dest / "scripts" / script.name)
    _copy(code_root / "00_Config", dest / "00_Config")


def _sandbox(dest: Path, novel_folder: str, inputs: str) -> Sandbox:
    novel_root = dest / novel_folder
    return Sandbox(
        root=dest, novel_root=novel_root, config_path=novel_root / ".system" / "config.yaml", inputs=inputs)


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
    _copy_code(code_root, dest)

    folders = [f"{novel_folder}/{name}" for name in (".system", "01_Glossary", "prompts")] + ["prompts/lean"]
    if tracked_at is None:
        for folder in folders:
            _copy(data_root / folder, dest / folder)
    else:
        _restore(data_root, tracked_at, folders, dest)

    present_day = ["RESEARCH_PROFILE.yaml", "NOVEL_PROFILE.yaml"]
    for chapter_id in chapter_ids:
        present_day += [f"03_Raw/{chapter_id}", f"04_Work/{chapter_id}/title.json"]
    for path in present_day:
        _copy(data_root / novel_folder / path, dest / novel_folder / path)
    return _sandbox(dest, novel_folder, tracked_at or "worktree")


def _copy_inputs(source: Path, dest: Path) -> None:
    """Copy everything but the code folders, as real files; a link that leads nowhere is left out."""
    def left_out(folder: str, names: list[str]) -> list[str]:
        # copytree's own ignore_dangling_symlinks looks for relative targets in the current directory.
        return [name for name in names
                if not Path(folder, name).exists() or (Path(folder) == source and name in CODE_FOLDERS)]

    shutil.copytree(source, dest, dirs_exist_ok=True, ignore=left_out)


def store_inputs(sandbox: Sandbox, inputs_dir: Path) -> None:
    """Copy what the sandbox took from the data root; call it before an engine can change the files."""
    _copy_inputs(sandbox.root, inputs_dir)


def has_inputs(inputs_dir: Path) -> bool:
    """Return whether the folder holds the stored files of a novel.

    Raises ValueError when it is, or holds, anything but real files and folders, and OSError
    when it is there but cannot be read.
    """
    def refuse(error: OSError) -> None:
        raise error

    try:
        mode = inputs_dir.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISLNK(mode) and not stat.S_ISDIR(mode):
        return False
    paths = [inputs_dir]
    for folder, names, filenames in os.walk(inputs_dir, onerror=refuse):
        paths += [Path(folder, name) for name in names + filenames]
    for path in paths:
        mode = path.lstat().st_mode
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise ValueError(f"Not a real file or folder: {path}")
    return any(path.relative_to(inputs_dir).parts[1:] == (".system", "config.yaml") and path.is_file()
               for path in paths[1:])


def restore_sandbox(*, inputs_dir: Path, code_root: Path, novel_folder: str, dest: Path, inputs: str) -> Sandbox:
    """Rebuild a sandbox in ``dest`` from stored inputs, reading nothing from the data root.

    ``inputs`` says where the stored files came from. ``has_inputs`` must have accepted the folder.
    """
    dest = dest.resolve()  # the engine reports resolved paths
    dest.mkdir(parents=True)
    _copy_code(code_root, dest)
    _copy_inputs(inputs_dir, dest)
    return _sandbox(dest, novel_folder, inputs)


def commit_before(data_root: Path, iso_time: str) -> str | None:
    """Return the last commit on HEAD made at or before the time, or None when there is none."""
    seconds = int(datetime.fromisoformat(iso_time).timestamp())
    try:
        found = _git(data_root, "rev-list", "-1", f"--before=@{seconds} +0000", "HEAD")
    except subprocess.CalledProcessError:  # not a repository, or no commit yet
        return None
    return found.decode("ascii").strip() or None
