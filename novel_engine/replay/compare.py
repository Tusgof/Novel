"""Replay the reference set through the candidate engine and report every difference."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile

from novel_engine.replay.engines import EngineHandle, load_engine
from novel_engine.replay.reference import (
    COMPARED_KEYS, ID_KEYS, RunReplayer, discover, folder_inside, read_entry, read_json, write_json)
from novel_engine.replay.runs import RecordedRun
from novel_engine.replay.sandbox import has_inputs


HARNESS_ERROR = "harness_error"


def _listed_chapters(reference_dir: Path) -> list[dict] | None:
    """Return the IDs of the chapters the summary calls replayable, or None when it is missing or unreadable."""
    summary = read_json(reference_dir / "summary.json")
    entries = summary.get("chapters") if isinstance(summary, dict) else None
    if not isinstance(entries, list) or not all(
            isinstance(entry, dict) and isinstance(entry.get("replayable"), bool)
            and all(isinstance(entry.get(key), str) for key in ID_KEYS) for entry in entries):
        return None
    return [{key: entry[key] for key in ID_KEYS} for entry in entries if entry["replayable"]]


def _unlisted_chapters(reference_dir: Path, listed: list[dict]) -> list[dict]:
    """Return the IDs of the stored chapters missing from ``listed``, as when the summary is older.

    Leaves out those that say they are not replayable; an unreadable one may have been.
    """
    unlisted = []
    for path in sorted(reference_dir.glob("*/*/*/chapter.json")):
        ids = dict(zip(ID_KEYS, path.parent.relative_to(reference_dir).parts))
        stored = read_json(path)
        if ids not in listed and not (isinstance(stored, dict) and stored.get("replayable") is False):
            unlisted.append(ids)
    return unlisted


def _harness_error(error_type: str) -> dict:
    return {"keys": [HARNESS_ERROR], "error_type": error_type}


def _compare_chapter(
    ids: dict, *, engine: EngineHandle, data_root: Path, code_root: Path, run: RecordedRun | None,
    reference_dir: Path, candidate_dir: Path, work_root: Path,
) -> dict:
    """Return the keys that differ, with the exception type when the harness failed."""
    try:
        chapter_dir = folder_inside(reference_dir, *ids.values())
        reference = read_entry(chapter_dir, ids)
        # An outcome that is not replayable proves nothing: the candidate may fail the same way.
        if reference is None or not reference["replayable"]:
            return {"keys": ["reference_missing"]}
        if not has_inputs(chapter_dir / "inputs"):
            return {"keys": ["inputs_missing"]}
    except ValueError as exc:  # an unsafe ID, or a link
        return _harness_error(type(exc).__name__)
    if run is None:  # the recording this chapter came from is gone
        return _harness_error("LookupError")

    work_dir = Path(tempfile.mkdtemp(dir=work_root))
    try:
        outcome = RunReplayer(
            engine=engine, data_root=data_root, code_root=code_root, run=run, work_dir=work_dir,
        ).replay_stored(
            ids["chapter_id"], results_dir=candidate_dir, inputs_dir=chapter_dir / "inputs",
            inputs=reference["inputs"])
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
    """Replay every replayable reference chapter from the inputs its entry stores.

    The data root gives the recorded answers, never the novel's files.

    Returns the summary written to ``<out_root>/candidate``. It names what differs but
    quotes nothing; the candidate's chapter.json files hold the details. A stored chapter
    that the reference summary leaves out is a mismatch, so a partial comparison cannot pass.
    """
    engine = load_engine(engine_name)
    out_root = out_root.resolve()
    reference_dir, candidate_dir, work_root = (
        folder_inside(out_root, name) for name in ("reference", "candidate", "work"))
    for folder in (candidate_dir, work_root):
        folder.mkdir(parents=True, exist_ok=True)
    summary_path = candidate_dir / "summary.json"
    summary_path.unlink(missing_ok=True)  # an earlier verdict must not outlive a comparison that fails

    listed = _listed_chapters(reference_dir)
    chapters = listed or []
    unlisted = _unlisted_chapters(reference_dir, chapters)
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
    mismatches += [{**ids, "keys": ["not_in_summary"]} for ids in unlisted]
    summary = {"compared": len(chapters) + len(unlisted), "matched": matched, "mismatches": mismatches}
    if listed is None:
        summary["reference_summary"] = "missing or unreadable"
    write_json(summary_path, summary)
    return summary
