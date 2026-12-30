"""Build the reference set from the recorded runs and check it against them."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from novel_engine.replay.chapter_replay import ChapterOutcome, replay_chapter
from novel_engine.replay.engines import EngineHandle, load_engine
from novel_engine.replay.runs import RecordedRun, discover_runs
from novel_engine.replay.sandbox import build_sandbox, commit_before


TRACKED_AT = ("auto", "worktree", "run-date")
GATE = {"replayable_chapters": 20, "replayable_novels": 3, "replayable_quarantined": 1}  # the least accepted
# Reasons that other tracked files cannot change.
FINAL_REASONS = ("no_trace_records", "real_call_attempted")


def folder_inside(root: Path, *names: str) -> Path:
    """Return root/names, which may get deleted, so every name must be safe and no link may lead elsewhere."""
    for name in names:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):  # the engine's own rule for run IDs
            raise ValueError(f"Not a single safe directory name: {name!r}")
    folder = root.joinpath(*names)
    if folder.resolve() != folder:
        raise ValueError(f"Folder is reached through a link: {folder}")
    return folder


def _run_date_commit(data_root: Path, run: RecordedRun) -> str | None:
    try:
        return commit_before(data_root, run.started_at)
    except ValueError:  # the report gives no usable time
        return None


class RunReplayer:
    """Replay the chapters of one run, each in a sandbox of its own under ``work_dir``.

    Separate sandboxes keep what one chapter promotes, or fails to copy, away from the next.
    """

    def __init__(self, *, engine: EngineHandle, data_root: Path, code_root: Path, run: RecordedRun, work_dir: Path):
        self.engine = engine
        self.data_root = data_root
        self.code_root = code_root
        self.run = run
        self.work_dir = work_dir

    def _failure(self, chapter_id: str, exc: Exception, inputs: str = "") -> ChapterOutcome:
        return ChapterOutcome(
            novel_id=self.run.novel_id, run_id=self.run.run_id, chapter_id=chapter_id, engine=self.engine.name,
            inputs=inputs, reason=f"harness_error:{type(exc).__name__}",
            error=str(exc).replace(str(self.work_dir), "<WORK>"))

    def _attempt(self, chapter_id: str, commit: str | None) -> tuple[ChapterOutcome, Path | None]:
        """Return the outcome and the folder holding its files, or no folder when the harness failed."""
        try:
            attempt_dir = Path(tempfile.mkdtemp(dir=self.work_dir))
            sandbox = build_sandbox(
                data_root=self.data_root, code_root=self.code_root, novel_folder=self.run.novel_folder,
                chapter_ids=[chapter_id], dest=attempt_dir / "ws", tracked_at=commit)
            out_dir = attempt_dir / "out"
            outcome = replay_chapter(
                engine=self.engine, sandbox=sandbox, trace_dir=self.run.run_dir / "trace", run_id=self.run.run_id,
                chapter_id=chapter_id, novel_id=self.run.novel_id, out_dir=out_dir)
        except Exception as exc:  # whatever is wrong with this chapter, the others still get their turn
            return self._failure(chapter_id, exc, commit or "worktree"), None
        return outcome, out_dir

    def _best_attempt(self, chapter_id: str, tracked_at: str) -> tuple[ChapterOutcome, Path | None]:
        if tracked_at not in TRACKED_AT:
            return self._attempt(chapter_id, tracked_at)
        if tracked_at == "run-date":
            commit = _run_date_commit(self.data_root, self.run)
            if commit is None:
                raise ValueError(f"No commit at or before the start of the run: {self.run.started_at!r}")
            return self._attempt(chapter_id, commit)
        first = self._attempt(chapter_id, None)
        if tracked_at == "auto" and not first[0].replayable and first[0].reason not in FINAL_REASONS:
            commit = _run_date_commit(self.data_root, self.run)
            if commit is not None:
                second = self._attempt(chapter_id, commit)
                if second[0].replayable:
                    return second
        return first

    def replay(self, chapter_id: str, *, results_dir: Path, tracked_at: str) -> ChapterOutcome:
        """Replay the chapter and put its files, if any, in ``results_dir`` in place of older ones.

        ``tracked_at`` is one of TRACKED_AT, or the commit to take the tracked files from.
        """
        try:
            target = folder_inside(results_dir, self.run.novel_id, self.run.run_id, chapter_id)
            if self.run.novel_folder in ("", ".", "..") or "/" in self.run.novel_folder:
                raise ValueError(f"Not a single folder name: {self.run.novel_folder!r}")
            if target.exists():
                shutil.rmtree(target)
            outcome, files = self._best_attempt(chapter_id, tracked_at)
            if files is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                files.rename(target)
        except Exception as exc:
            return self._failure(chapter_id, exc)
        return outcome


def _summary_entry(outcome: ChapterOutcome) -> dict:
    """Return the outcome without the engine's error message, which may quote the chapter.

    The hash still tells two messages apart, and chapter.json keeps the full one.
    """
    entry = outcome.to_dict()
    if outcome.error and not outcome.reason.startswith("harness_error:"):
        error_type = re.match(r"([A-Za-z_]\w*): ", outcome.error)
        digest = hashlib.sha256(outcome.error.encode("utf-8")).hexdigest()
        entry["error"] = f"{error_type[1] if error_type else 'Error'} [sha256 {digest}]"
    return entry


def _summarize(outcomes: list[ChapterOutcome]) -> dict:
    replayable = [outcome for outcome in outcomes if outcome.replayable]
    return {
        "replayable_chapters": len({(item.novel_id, item.chapter_id) for item in replayable}),
        "replayable_novels": len({item.novel_id for item in replayable}),
        "replayable_quarantined": len(
            {(item.novel_id, item.chapter_id) for item in replayable if item.status == "quarantined"}),
        "unreplayable_by_reason": dict(
            Counter(item.reason.partition("#")[0] for item in outcomes if not item.replayable)),
        "chapters": [_summary_entry(outcome) for outcome in outcomes],
    }


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def discover(data_root: Path) -> list[RecordedRun]:
    return discover_runs(data_root, data_root / "00_Config" / "novel_registry.json")


def build_reference(
    *,
    data_root: Path,
    code_root: Path,
    out_root: Path,
    engine_name: str = "novel_pipeline",
    tracked_at: str = "auto",
    novels: list[str] | None = None,
) -> dict:
    """Replay every recorded chapter and return the summary written to ``<out_root>/reference``.

    ``tracked_at`` picks the tracked files: today's ("worktree"), those of the last commit
    before the run ("run-date"), or today's first and the commit's when that fails ("auto").
    """
    if tracked_at not in TRACKED_AT:
        raise ValueError(f"tracked_at must be one of {TRACKED_AT}, got {tracked_at!r}")
    engine = load_engine(engine_name)
    out_root = out_root.resolve()
    reference_dir, work_root = folder_inside(out_root, "reference"), folder_inside(out_root, "work")
    outcomes: list[ChapterOutcome] = []
    for folder in (reference_dir, work_root):
        folder.mkdir(parents=True, exist_ok=True)
    for run in discover(data_root):
        if novels is not None and run.novel_id not in novels:
            continue
        work_dir = Path(tempfile.mkdtemp(dir=work_root))
        try:
            replayer = RunReplayer(
                engine=engine, data_root=data_root, code_root=code_root, run=run, work_dir=work_dir)
            for chapter in run.chapters:
                outcomes.append(
                    replayer.replay(chapter["chapter_id"], results_dir=reference_dir, tracked_at=tracked_at))
        finally:
            shutil.rmtree(work_dir)
    summary = _summarize(outcomes)
    write_json(reference_dir / "summary.json", summary)
    return summary


def gate(summary: dict) -> list[str]:
    """Return one message for each threshold the reference set does not reach."""
    return [f"{key} is {summary[key]}, needs at least {least}" for key, least in GATE.items() if summary[key] < least]


def _same_text(left: Path, right: Path) -> bool:
    return left.read_bytes().replace(b"\r\n", b"\n") == right.read_bytes().replace(b"\r\n", b"\n")


def crosscheck(*, data_root: Path, out_root: Path) -> dict:
    """Compare the replayable chapters of the reference set with what their runs recorded.

    ``matched`` counts the chapters without a finding. A chapter that has a staged file in
    the reference set but none in the run is listed in ``no_recorded_file``, and so is one
    whose run is gone or no longer reports it.
    """
    reference_dir = out_root / "reference"
    summary = json.loads((reference_dir / "summary.json").read_text(encoding="utf-8"))
    recorded_chapters = {
        (run.novel_id, run.run_id, chapter["chapter_id"]): (run.run_dir, chapter["status"])
        for run in discover(data_root) for chapter in run.chapters
    }
    matched, differs, no_recorded_file = 0, [], []
    for entry in summary["chapters"]:
        if not entry["replayable"]:
            continue
        ids = {key: entry[key] for key in ("novel_id", "run_id", "chapter_id")}
        if tuple(ids.values()) not in recorded_chapters:
            no_recorded_file.append(ids)
            continue
        run_dir, recorded_status = recorded_chapters[tuple(ids.values())]
        chapter_id = entry["chapter_id"]
        staged = reference_dir.joinpath(*ids.values()) / "staged.md"
        recorded = run_dir / "_staged_output" / chapter_id / f"{chapter_id}.md"

        kinds = []
        missing = staged.is_file() and not recorded.is_file()
        if missing:
            no_recorded_file.append(ids)
        elif recorded.is_file() and not (staged.is_file() and _same_text(staged, recorded)):
            kinds.append("staged")
        if entry["status"] != recorded_status:
            kinds.append("status")
        differs += [{**ids, "kind": kind} for kind in kinds]
        matched += not missing and not kinds
    result = {"matched": matched, "differs": differs, "no_recorded_file": no_recorded_file}
    write_json(reference_dir / "crosscheck.json", result)
    return result
