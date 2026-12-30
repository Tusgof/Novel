"""Replay the reference set through the candidate engine and report every difference."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import tempfile

from novel_engine.replay.engines import EngineHandle, load_engine
from novel_engine.replay.reference import RunReplayer, discover, folder_inside, write_json
from novel_engine.replay.runs import RecordedRun


COMPARED_KEYS = ("replayable", "reason", "served", "staged_sha256", "status", "error", "sentinel_counts")
ID_KEYS = ("novel_id", "run_id", "chapter_id")
HARNESS_ERROR = "harness_error"


def _replayable_chapters(reference_dir: Path) -> list[dict]:
    """Return the IDs of the chapters to compare, none when the summary is missing or unreadable."""
    try:
        summary = json.loads((reference_dir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{key: entry[key] for key in ID_KEYS} for entry in summary["chapters"] if entry["replayable"]]


def _read_reference(chapter_dir: Path, ids: dict) -> dict | None:
    """Return the chapter's stored outcome, or None when it cannot prove a match.

    An outcome that is not replayable proves nothing: the candidate may fail the same way.
    """
    try:
        stored = json.loads((chapter_dir / "chapter.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    usable = (
        isinstance(stored, dict)
        and all(key in stored for key in COMPARED_KEYS)
        and {key: stored.get(key) for key in ID_KEYS} == ids
        and stored["replayable"] is True
        and re.fullmatch(r"worktree|[0-9a-f]{40}|[0-9a-f]{64}", str(stored.get("inputs")))
    )
    return stored if usable else None


def _harness_error(error_type: str) -> dict:
    return {"keys": [HARNESS_ERROR], "error_type": error_type}


def _compare_chapter(
    ids: dict, *, engine: EngineHandle, data_root: Path, code_root: Path, run: RecordedRun | None,
    reference_dir: Path, candidate_dir: Path, work_root: Path,
) -> dict:
    """Return the keys that differ, with the exception type when the harness failed."""
    try:
        reference = _read_reference(folder_inside(reference_dir, *ids.values()), ids)
    except ValueError as exc:  # an unsafe ID, or a link
        return _harness_error(type(exc).__name__)
    if reference is None:
        return {"keys": ["reference_missing"]}
    if run is None:  # the recording this chapter came from is gone
        return _harness_error("LookupError")

    work_dir = Path(tempfile.mkdtemp(dir=work_root))
    try:
        outcome = RunReplayer(
            engine=engine, data_root=data_root, code_root=code_root, run=run, work_dir=work_dir,
        ).replay(ids["chapter_id"], results_dir=candidate_dir, tracked_at=reference["inputs"])
    finally:
        shutil.rmtree(work_dir)
    kind, _, error_type = outcome.reason.partition(":")
    if kind == HARNESS_ERROR:
        return _harness_error(error_type)
    candidate = json.loads(json.dumps(outcome.to_dict()))  # the types the reference has after its own trip
    return {"keys": [key for key in COMPARED_KEYS if candidate[key] != reference[key]]}


def compare_candidate(
    *, data_root: Path, code_root: Path, out_root: Path, engine_name: str = "novel_engine",
) -> dict:
    """Replay every replayable reference chapter from the inputs its reference used.

    Returns the summary written to ``<out_root>/candidate``. It names what differs but
    quotes nothing; the candidate's chapter.json files hold the details.
    """
    engine = load_engine(engine_name)
    out_root = out_root.resolve()
    reference_dir, candidate_dir, work_root = (
        folder_inside(out_root, name) for name in ("reference", "candidate", "work"))
    for folder in (candidate_dir, work_root):
        folder.mkdir(parents=True, exist_ok=True)
    summary_path = candidate_dir / "summary.json"
    summary_path.unlink(missing_ok=True)  # an earlier verdict must not outlive a comparison that fails

    chapters = _replayable_chapters(reference_dir)
    runs = {(run.novel_id, run.run_id): run for run in discover(data_root)} if chapters else {}
    matched, mismatches = 0, []
    for ids in chapters:
        difference = _compare_chapter(
            ids, engine=engine, data_root=data_root, code_root=code_root,
            run=runs.get((ids["novel_id"], ids["run_id"])),
            reference_dir=reference_dir, candidate_dir=candidate_dir, work_root=work_root)
        if difference["keys"]:
            mismatches.append({**ids, **difference})
        else:
            matched += 1
    summary = {"compared": len(chapters), "matched": matched, "mismatches": mismatches}
    write_json(summary_path, summary)
    return summary
