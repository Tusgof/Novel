"""Replay the reference set through the candidate engine and report every difference."""

from __future__ import annotations

from contextlib import suppress
import json
from pathlib import Path
import shutil
import tempfile

from novel_engine.replay.engines import EngineHandle, load_engine
from novel_engine.replay.reference import (
    COMPARED_KEYS, ID_KEYS, RunReplayer, discover, folder_inside, read_entry, read_json, stored_ids,
    write_json)
from novel_engine.replay.runs import RecordedRun
from novel_engine.replay.sandbox import has_inputs


HARNESS_ERROR = "harness_error"


class SameEngineError(ValueError):
    """The candidate is the only engine the reference set was built with."""


def _read_json(path: Path) -> object:
    """Return the file's content, or None when there is no usable one, whatever the reason."""
    try:
        return read_json(path)
    except OSError:
        return None


def _listed_chapters(reference_dir: Path) -> list[dict] | None:
    """Return the IDs of the chapters the summary calls replayable, or None when it is missing or unreadable."""
    summary = _read_json(reference_dir / "summary.json")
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
    for ids in stored_ids(reference_dir):
        stored = _read_json(reference_dir.joinpath(*ids.values()) / "chapter.json")
        if ids not in listed and not (isinstance(stored, dict) and stored.get("replayable") is False):
            unlisted.append(ids)
    return unlisted


def _reference_engines(reference_dir: Path, chapters: list[dict]) -> list[str]:
    """Return the engines that built the chapters, leaving out entries that cannot be compared."""
    engines = set()
    for ids in chapters:
        try:
            entry = read_entry(folder_inside(reference_dir, *ids.values()), ids)
        except (OSError, ValueError):  # not readable, an unsafe ID, or a link
            continue
        if entry is not None and entry["replayable"]:
            engines.add(entry["engine"])
    return sorted(engines)


def _remove_old_result(candidate_dir: Path, ids: dict) -> None:
    """Remove what an earlier comparison left for the chapter; raises ValueError for an unsafe ID or a link."""
    old = folder_inside(candidate_dir, *ids.values())
    if old.exists():
        shutil.rmtree(old)


def _harness_error(error_type: str) -> dict:
    return {"keys": [HARNESS_ERROR], "error_type": error_type}


def _compare_chapter(
    ids: dict, *, engine: EngineHandle, data_root: Path, code_root: Path, run: RecordedRun | None,
    reference_dir: Path, candidate_dir: Path, work_root: Path,
) -> dict:
    """Return the keys that differ, with the exception type when the harness failed."""
    try:
        _remove_old_result(candidate_dir, ids)
    except ValueError as exc:  # an unsafe ID, or a link
        return _harness_error(type(exc).__name__)
    try:
        chapter_dir = folder_inside(reference_dir, *ids.values())
        reference = read_entry(chapter_dir, ids)
        # An outcome that is not replayable proves nothing: the candidate may fail the same way.
        if reference is None or not reference["replayable"]:
            return {"keys": ["reference_missing"]}
        if not has_inputs(chapter_dir / "inputs"):
            return {"keys": ["inputs_missing"]}
    except (OSError, ValueError) as exc:  # not readable, or a link
        return _harness_error(type(exc).__name__)
    if run is None:  # the recording this chapter came from is gone
        return {"keys": ["run_missing"]}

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
    allow_same_engine: bool = False,
) -> dict:
    """Replay every replayable reference chapter from the inputs its entry stores.

    The data root gives the recorded answers, never the novel's files.

    Returns the summary written to ``<out_root>/candidate``. It names what differs but
    quotes nothing; the candidate's chapter.json files hold the details. A stored chapter
    that the reference summary leaves out is a mismatch, so a partial comparison cannot pass.

    Raises SameEngineError when the candidate built the whole reference set itself, because
    such a comparison proves nothing, unless ``allow_same_engine`` is set.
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
    reference_engines = _reference_engines(reference_dir, chapters)
    if reference_engines == [engine.name] and not allow_same_engine:
        raise SameEngineError(f"{engine.name} built the whole reference set, so comparing it proves nothing")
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
    for ids in unlisted:
        with suppress(ValueError):  # nothing can be stored under an unsafe ID, and links are left alone
            _remove_old_result(candidate_dir, ids)
        mismatches.append({**ids, "keys": ["not_in_summary"]})
    summary = {"engine": engine.name, "reference_engines": reference_engines,
               "compared": len(chapters) + len(unlisted), "matched": matched, "mismatches": mismatches}
    if listed is None:
        summary["reference_summary"] = "missing or unreadable"
    write_json(summary_path, summary)
    return summary
