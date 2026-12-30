"""Find the recorded production runs of every registered novel."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys


@dataclass(frozen=True)
class RecordedRun:
    novel_folder: str
    novel_id: str
    run_id: str  # the run folder's name; unlike the ID in the report it is unique within a novel
    run_dir: Path
    started_at: str
    chapters: list[dict]  # chapter_id, status and error, as recorded


def _read_report(path: Path, data_root: Path) -> dict:
    """Return the run report, or an empty one, after a line on stderr, when the file is not usable."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # ValueError covers both bad JSON and bad UTF-8
        report = None
    if isinstance(report, dict):
        return report
    print(f"skipped, not a readable run report: {os.path.relpath(path, data_root)}", file=sys.stderr)
    return {}


def _recorded_chapters(report: dict) -> list[dict]:
    chapters = report.get("chapters")
    return [
        {key: str(chapter.get(key) or "") for key in ("chapter_id", "status", "error")}
        for chapter in (chapters if isinstance(chapters, list) else [])
        if isinstance(chapter, dict)
    ]


def _registered_novels(registry_path: Path) -> list[dict]:
    return json.loads(registry_path.read_text(encoding="utf-8"))["novels"]


def registered_ids(registry_path: Path) -> list[str]:
    return [novel["slug"] for novel in _registered_novels(registry_path)]


def discover_runs(data_root: Path, registry_path: Path) -> list[RecordedRun]:
    """Return the production runs in registry order, then by run folder name."""
    runs: list[RecordedRun] = []
    for novel in _registered_novels(registry_path):
        runs_dir = data_root / novel["folder"] / "04_Work" / "_lean_runs"
        for report_path in sorted(runs_dir.glob("*/lean_run_report.json")):
            report = _read_report(report_path, data_root)
            if report.get("mode") != "production":
                continue
            runs.append(RecordedRun(
                novel_folder=novel["folder"],
                novel_id=novel["slug"],
                run_id=report_path.parent.name,
                run_dir=report_path.parent,
                started_at=str(report.get("started_at") or ""),
                chapters=_recorded_chapters(report),
            ))
    return runs
