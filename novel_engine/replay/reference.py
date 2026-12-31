"""Build the reference set from the recorded runs and check it against them."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from novel_engine.replay.chapter_replay import ChapterOutcome, replay_chapter, require_safe_name
from novel_engine.replay.engines import EngineHandle, load_engine
from novel_engine.replay.runs import RecordedRun, discover_runs, registered_ids
from novel_engine.replay.sandbox import (
    Sandbox, build_sandbox, commit_before, has_inputs, restore_sandbox, store_inputs)


TRACKED_AT = ("auto", "worktree", "run-date")
GATE = {"replayable_chapters": 20, "replayable_novels": 3, "replayable_quarantined": 1}  # the least accepted
# Reasons that other tracked files cannot change.
FINAL_REASONS = ("no_trace_folder", "no_trace_records", "real_call_attempted")
# What became of a chapter, as counted in the summary of the build.
KEPT_AFTER_FAILURE = "kept_after_failure"  # its good entry stays, because the new result is not replayable
NOT_STORED = "not_stored"  # there is no safe place for its entry
ASIDE = ".replaced"  # beside the entries of a run; holds an old entry while a new one takes its place
ID_KEYS = ("novel_id", "run_id", "chapter_id")
COMPARED_KEYS = ("replayable", "reason", "served", "staged_sha256", "status", "error", "sentinel_counts")


class UnknownNovelError(ValueError):
    """The build was limited to a novel that is not registered."""


class ForeignReferenceError(ValueError):
    """The reference set holds entries of another engine, which this build could not make again."""


def folder_inside(root: Path, *names: str) -> Path:
    """Return root/names, which may get deleted, so every name must be safe and no link may lead elsewhere."""
    for name in names:
        require_safe_name(name)
    folder = root.joinpath(*names)
    if folder.resolve() != folder:
        raise ValueError(f"Folder is reached through a link: {folder}")
    return folder


def read_json(path: Path) -> object:
    """Return the file's content, or None when it is missing or not JSON.

    Raises any other OSError: a file that cannot be read for the moment is not missing.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):  # ValueError covers both bad JSON and bad UTF-8
        return None


def read_entry(chapter_dir: Path, ids: dict) -> dict | None:
    """Return the outcome stored for the chapter, or None when it is missing or unusable."""
    stored = read_json(chapter_dir / "chapter.json")
    usable = (
        isinstance(stored, dict)
        and all(key in stored for key in COMPARED_KEYS)
        and {key: stored.get(key) for key in ID_KEYS} == ids
        and isinstance(stored["replayable"], bool)
        and all(isinstance(stored.get(key), str) for key in ("engine", "inputs", "reason", "status", "error"))
        and (re.fullmatch(r"worktree|[0-9a-f]{40}|[0-9a-f]{64}", stored["inputs"])
             or stored["inputs"] == "" and not stored["replayable"])  # the harness failed before it chose any
    )
    return stored if usable else None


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

    def _attempt(
        self, chapter_id: str, make_sandbox: Callable[[Path], Sandbox], inputs: str, *, keep_inputs: bool,
    ) -> tuple[ChapterOutcome, Path | None]:
        """Return the outcome and the folder holding its files, or no folder when the harness failed.

        With ``keep_inputs`` the files of a replayable chapter include what the sandbox took from the data root.
        """
        try:
            if self.run.novel_folder in ("", ".", "..") or "/" in self.run.novel_folder:
                raise ValueError(f"Not a single folder name: {self.run.novel_folder!r}")
            attempt_dir = Path(tempfile.mkdtemp(dir=self.work_dir))
            sandbox_dir, inputs_dir, out_dir = (attempt_dir / name for name in ("ws", "inputs", "out"))
            try:
                sandbox = make_sandbox(sandbox_dir)
                if keep_inputs:
                    store_inputs(sandbox, inputs_dir)
                outcome = replay_chapter(
                    engine=self.engine, sandbox=sandbox, trace_dir=self.run.run_dir / "trace",
                    run_id=self.run.run_id, chapter_id=chapter_id, novel_id=self.run.novel_id, out_dir=out_dir)
                if keep_inputs and outcome.replayable:
                    inputs_dir.rename(out_dir / "inputs")
            finally:  # only the outcome's own files are still needed
                for folder in (sandbox_dir, inputs_dir):
                    if folder.exists():
                        shutil.rmtree(folder)
        except Exception as exc:  # whatever is wrong with this chapter, the others still get their turn
            return self._failure(chapter_id, exc, inputs), None
        return outcome, out_dir

    def _attempt_from_data_root(self, chapter_id: str, commit: str | None) -> tuple[ChapterOutcome, Path | None]:
        def make_sandbox(dest: Path) -> Sandbox:
            return build_sandbox(
                data_root=self.data_root, code_root=self.code_root, novel_folder=self.run.novel_folder,
                chapter_ids=[chapter_id], dest=dest, tracked_at=commit)

        return self._attempt(chapter_id, make_sandbox, commit or "worktree", keep_inputs=True)

    def _best_attempt(self, chapter_id: str, tracked_at: str) -> tuple[ChapterOutcome, Path | None]:
        if tracked_at == "run-date":
            commit = _run_date_commit(self.data_root, self.run)
            if commit is None:
                raise ValueError(f"No commit at or before the start of the run: {self.run.started_at!r}")
            return self._attempt_from_data_root(chapter_id, commit)
        first = self._attempt_from_data_root(chapter_id, None)
        if tracked_at == "auto" and not first[0].replayable and first[0].reason not in FINAL_REASONS:
            commit = _run_date_commit(self.data_root, self.run)
            if commit is not None:
                second = self._attempt_from_data_root(chapter_id, commit)
                if second[0].replayable:
                    return second
        return first

    def _store(self, files: Path, target: Path) -> None:
        """Put the folder in place of an older one, which is back if that fails or is interrupted.

        The older one waits beside its place, not in the work folder, so that it outlives this
        build if it cannot be put back; ``settle_aside`` does that later.
        """
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            files.rename(target)
            return
        trash = Path(tempfile.mkdtemp(dir=self.work_dir)) / "replaced"
        aside = _aside(target)
        aside.parent.mkdir(exist_ok=True)
        if aside.resolve() != aside or aside.exists():
            raise ValueError(f"No free place to put the old entry aside: {aside}")
        try:
            target.rename(aside)
            files.rename(target)
        except BaseException:
            with suppress(OSError):  # the first failure is the one to report
                if aside.exists() and not target.exists():
                    aside.rename(target)
            raise
        else:
            with suppress(OSError):  # the new entry is in place; the next build removes the old one
                aside.rename(trash)
        finally:
            with suppress(OSError):  # not empty
                aside.parent.rmdir()

    def _store_failure(self, outcome: ChapterOutcome, target: Path) -> None:
        files = Path(tempfile.mkdtemp(dir=self.work_dir)) / "out"
        files.mkdir()
        write_json(files / "chapter.json", outcome.to_dict())
        self._store(files, target)

    def replay(self, chapter_id: str, *, results_dir: Path, tracked_at: str, replace: bool) -> str:
        """Replay the chapter from the data root's files, picked by ``tracked_at``, one of TRACKED_AT.

        A good entry is attempted only with ``replace``, and only a replayable result takes its
        place. An entry that is not good gives way to any outcome, a harness failure included.

        Returns KEPT_AFTER_FAILURE, NOT_STORED, or "" for anything else. What the stored entry
        does not show is named on stderr, without the text of the error.
        """
        ids = dict(zip(ID_KEYS, (self.run.novel_id, self.run.run_id, chapter_id)))
        name = " ".join(ids.values())
        try:
            target = folder_inside(results_dir, *ids.values())
        except ValueError as exc:  # an unsafe name, or a link: there is no safe place to store anything
            print(f"{name}: {self._failure(chapter_id, exc).reason}; not stored", file=sys.stderr)
            return NOT_STORED
        if not settle_aside(target, ids, self.work_dir):
            return ""
        try:
            good = is_good_entry(target, ids)
        except OSError as exc:
            print(f"{name}: the stored entry cannot be read ({type(exc).__name__}); left alone", file=sys.stderr)
            return ""
        if good and not replace:
            return ""

        try:
            outcome, files = self._best_attempt(chapter_id, tracked_at)
            if files is not None and (outcome.replayable or not good):
                self._store(files, target)
        except Exception as exc:
            outcome, files = self._failure(chapter_id, exc), None
        note, result = "", ""
        if good and not outcome.replayable:
            settle_aside(target, ids, self.work_dir)  # in case the swap could not be undone at once
            note, result = "; the stored entry was kept", KEPT_AFTER_FAILURE
        elif files is None:
            try:
                self._store_failure(outcome, target)
            except Exception:
                note, result = "; not stored", NOT_STORED
        if result or outcome.reason.startswith("harness_error:"):
            print(f"{name}: {outcome.reason}{note}", file=sys.stderr)
        return result

    def replay_stored(self, chapter_id: str, *, results_dir: Path, inputs_dir: Path, inputs: str) -> ChapterOutcome:
        """Replay the chapter from the inputs a reference entry stores; ``inputs`` says where they came from.

        A harness failure is only returned.
        """
        def make_sandbox(dest: Path) -> Sandbox:
            return restore_sandbox(
                inputs_dir=inputs_dir, code_root=self.code_root, novel_folder=self.run.novel_folder,
                dest=dest, inputs=inputs)

        try:
            target = folder_inside(results_dir, self.run.novel_id, self.run.run_id, chapter_id)
            outcome, files = self._attempt(chapter_id, make_sandbox, inputs, keep_inputs=False)
            if files is not None:
                self._store(files, target)
        except Exception as exc:
            return self._failure(chapter_id, exc)
        return outcome


def is_good_entry(chapter_dir: Path, ids: dict) -> bool:
    """Return whether the folder holds a replayable entry that a comparison can use.

    Raises OSError when that cannot be told, because the entry is there and cannot be read.
    """
    entry = read_entry(chapter_dir, ids)
    try:
        return entry is not None and entry["replayable"] and has_inputs(chapter_dir / "inputs")
    except ValueError:  # a link
        return False


def _aside(target: Path) -> Path:
    """Return where an entry waits while another takes its place.

    It is one folder deeper than the entries, so nothing that lists them finds it, and no
    chapter can have the name of the folder between.
    """
    return target.parent / ASIDE / target.name


def settle_aside(target: Path, ids: dict, work_dir: Path) -> bool:
    """Put back the entry an earlier build left aside, or remove it when a good one has its place.

    Returns whether nothing is left aside. An entry that cannot be read, or that is reached
    through a link, is left alone.
    """
    aside = _aside(target)
    try:
        if not os.path.lexists(aside):
            return True
        if aside.resolve() != aside:
            raise ValueError(f"Folder is reached through a link: {aside}")
        trash = Path(tempfile.mkdtemp(dir=work_dir)) / "replaced"
        aside_is_good = is_good_entry(aside, ids)
        if is_good_entry(target, ids) or target.exists() and not aside_is_good:
            aside.rename(trash)
        else:
            if target.exists():
                target.rename(trash)
            aside.rename(target)
            print(f"{' '.join(ids.values())}: put back the entry left at {aside}", file=sys.stderr)
        with suppress(OSError):  # not empty
            aside.parent.rmdir()
    except (OSError, ValueError) as exc:
        print(f"{' '.join(ids.values())}: cannot settle the entry left aside ({type(exc).__name__}); "
              "left alone", file=sys.stderr)
        return False
    return True


def _entries_aside(reference_dir: Path) -> list[Path]:
    return sorted(reference_dir.glob(f"*/*/{ASIDE}/*"))


def _settle_all_aside(reference_dir: Path, work_dir: Path) -> None:
    for aside in _entries_aside(reference_dir):
        ids = dict(zip(ID_KEYS, (*aside.parent.parent.relative_to(reference_dir).parts, aside.name)))
        with suppress(ValueError):  # an unsafe name, or a link; the build ends by naming what is left
            settle_aside(folder_inside(reference_dir, *ids.values()), ids, work_dir)


def stored_ids(reference_dir: Path) -> list[dict]:
    """Return the IDs of every chapter that has a chapter.json, even one that cannot be read."""
    found = []
    for chapter_dir in sorted(reference_dir.glob("*/*/*")):
        if chapter_dir.name == ASIDE:
            continue
        try:
            (chapter_dir / "chapter.json").lstat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:  # it cannot even be looked for
            pass
        found.append(dict(zip(ID_KEYS, chapter_dir.relative_to(reference_dir).parts)))
    return found


def _stored_outcomes(reference_dir: Path) -> list[dict]:
    """Return the outcome of every stored chapter, whoever built it.

    One that cannot be read is listed as not replayable, so that it is not lost from sight.
    """
    outcomes = []
    for ids in stored_ids(reference_dir):
        try:
            entry = read_entry(folder_inside(reference_dir, *ids.values()), ids)
        except (OSError, ValueError):  # not readable, an unsafe name, or a link
            entry = None
        outcomes.append(entry or ChapterOutcome(**ids, engine="", inputs="", reason="entry_unreadable").to_dict())
    return outcomes


def _refuse_foreign_entries(reference_dir: Path, engine_name: str) -> None:
    """Raise ForeignReferenceError when any entry, one left aside included, names another engine as its builder.

    An entry needs only that name to count, even if no comparison could use it. One that cannot be read is passed over.
    """
    entries = [reference_dir.joinpath(*ids.values()) for ids in stored_ids(reference_dir)]
    found = set()
    for entry in entries + _entries_aside(reference_dir):
        try:
            stored = read_json(entry / "chapter.json")
        except OSError:
            continue
        if isinstance(stored, dict) and isinstance(stored.get("engine"), str):
            found.add(stored["engine"])
    foreign = sorted(found - {engine_name})
    if foreign:
        raise ForeignReferenceError(
            f"The reference set in {reference_dir} holds entries built by {', '.join(foreign)}, "
            f"which {engine_name} must not replace; use another --out")


def _summary_entry(outcome: dict) -> dict:
    """Return the outcome without the engine's error message, which may quote the chapter.

    The hash still tells two messages apart, and chapter.json keeps the full one.
    """
    error = outcome["error"]
    if not error or outcome["reason"].startswith("harness_error:"):
        return outcome
    error_type = re.match(r"([A-Za-z_]\w*): ", error)
    digest = hashlib.sha256(error.encode("utf-8")).hexdigest()
    return {**outcome, "error": f"{error_type[1] if error_type else 'Error'} [sha256 {digest}]"}


def _summarize(outcomes: list[dict]) -> dict:
    replayable = [outcome for outcome in outcomes if outcome["replayable"]]
    return {
        "replayable_chapters": len({(item["novel_id"], item["chapter_id"]) for item in replayable}),
        "replayable_novels": len({item["novel_id"] for item in replayable}),
        "replayable_quarantined": len(
            {(item["novel_id"], item["chapter_id"]) for item in replayable if item["status"] == "quarantined"}),
        "unreplayable_by_reason": dict(
            Counter(item["reason"].partition("#")[0] for item in outcomes if not item["replayable"])),
        "chapters": [_summary_entry(outcome) for outcome in outcomes],
    }


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _registry_path(data_root: Path) -> Path:
    return data_root / "00_Config" / "novel_registry.json"


def discover(data_root: Path) -> list[RecordedRun]:
    return discover_runs(data_root, _registry_path(data_root))


@contextmanager
def _work_folder(work_root: Path) -> Iterator[Path]:
    work_dir = Path(tempfile.mkdtemp(dir=work_root))
    try:
        yield work_dir
    finally:
        shutil.rmtree(work_dir)


def build_reference(
    *,
    data_root: Path,
    code_root: Path,
    out_root: Path,
    engine_name: str = "novel_engine",
    tracked_at: str = "auto",
    novels: list[str] | None = None,
    replace: bool = False,
) -> dict:
    """Replay the recorded chapters and return the summary written to ``<out_root>/reference``.

    Good entries, which are replayable and hold their inputs, are kept as they are, unless
    ``replace`` is set and the new result is replayable too. The summary counts, for this build
    only, the good entries that a failed attempt left in place and the chapters not stored.
    ``novels`` limits what is attempted. The summary always lists every stored chapter. It is
    removed first and written last, so a build that was stopped leaves none. The result of an
    earlier crosscheck is removed as well.

    ``tracked_at`` picks the tracked files: today's ("worktree"), those of the last commit
    before the run ("run-date"), or today's first and the commit's when that fails ("auto").

    Raises ForeignReferenceError, before touching any file, when another engine built any entry
    of the set, whatever ``replace`` and ``novels`` say.
    """
    if tracked_at not in TRACKED_AT:
        raise ValueError(f"tracked_at must be one of {TRACKED_AT}, got {tracked_at!r}")
    unknown = sorted(set(novels or ()) - set(registered_ids(_registry_path(data_root))))
    if unknown:
        raise UnknownNovelError(f"Not a registered novel: {', '.join(map(repr, unknown))}")
    engine = load_engine(engine_name)
    out_root = out_root.resolve()
    reference_dir, work_root = folder_inside(out_root, "reference"), folder_inside(out_root, "work")
    _refuse_foreign_entries(reference_dir, engine.name)
    summary_path = reference_dir / "summary.json"
    for folder in (reference_dir, work_root):
        folder.mkdir(parents=True, exist_ok=True)
    for path in (summary_path, reference_dir / "crosscheck.json"):
        path.unlink(missing_ok=True)
    results: Counter[str] = Counter()
    try:
        with _work_folder(work_root) as work_dir:
            _settle_all_aside(reference_dir, work_dir)
        for run in discover(data_root):
            if novels is not None and run.novel_id not in novels:
                continue
            with _work_folder(work_root) as work_dir:
                replayer = RunReplayer(
                    engine=engine, data_root=data_root, code_root=code_root, run=run, work_dir=work_dir)
                for chapter in run.chapters:
                    results[replayer.replay(
                        chapter["chapter_id"], results_dir=reference_dir, tracked_at=tracked_at, replace=replace)] += 1
    finally:
        for aside in _entries_aside(reference_dir):
            print(f"an earlier entry is still at {aside}; the next build tries again to settle it", file=sys.stderr)
    summary = {**_summarize(_stored_outcomes(reference_dir)),
               **{key: results[key] for key in (KEPT_AFTER_FAILURE, NOT_STORED)}}
    write_json(summary_path, summary)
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
    whose run is gone or no longer reports it. One that is reached through a link is not read;
    it is listed in ``differs`` as a harness error, the way a comparison reports it.
    """
    reference_dir = folder_inside(out_root.resolve(), "reference")
    result_path = reference_dir / "crosscheck.json"
    result_path.unlink(missing_ok=True)  # an earlier result must not outlive a check that fails
    summary = json.loads((reference_dir / "summary.json").read_text(encoding="utf-8"))
    recorded_chapters = {
        (run.novel_id, run.run_id, chapter["chapter_id"]): (run.run_dir, chapter["status"])
        for run in discover(data_root) for chapter in run.chapters
    }
    matched, differs, no_recorded_file = 0, [], []
    for entry in summary["chapters"]:
        if not entry["replayable"]:
            continue
        ids = {key: entry[key] for key in ID_KEYS}
        if tuple(ids.values()) not in recorded_chapters:
            no_recorded_file.append(ids)
            continue
        try:
            staged = folder_inside(reference_dir, *ids.values(), "staged.md")
        except ValueError as exc:  # an unsafe name, or a link
            differs.append({**ids, "kind": "harness_error", "error_type": type(exc).__name__})
            continue
        run_dir, recorded_status = recorded_chapters[tuple(ids.values())]
        chapter_id = entry["chapter_id"]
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
    write_json(result_path, result)
    return result
