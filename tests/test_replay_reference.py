from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from novel_engine.replay import reference
from novel_engine.replay.__main__ import main
from novel_engine.replay.chapter_replay import replay_chapter
from novel_engine.replay.engines import load_engine
from novel_engine.replay.reference import build_reference, crosscheck, gate
from novel_engine.replay.runs import discover_runs
from novel_engine.replay.sandbox import build_sandbox
from tests.replay_fixture import (
    CHAPTERS, add_second_novel, build_recorded_fixture, mark_built_by, write_glossary_term)
from tests.support import ROOT, snapshot, tree_digest


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()
        self.fixture = build_recorded_fixture(self.tmp / "data", load_engine("novel_engine"))
        self.data_root = self.fixture.data_root
        self.novel_root = self.data_root / self.fixture.novel_folder
        self.runs_dir = self.novel_root / "04_Work/_lean_runs"
        self.run_dir = self.runs_dir / self.fixture.run_id
        self.report_path = self.run_dir / "lean_run_report.json"
        self.out = self.data_root / "04_Work/replay"
        self.reference = self.out / "reference" / self.fixture.novel_id / self.fixture.run_id

    def _build(self, tracked_at="worktree", **kwargs):
        return build_reference(
            data_root=self.data_root, code_root=ROOT, out_root=self.out, tracked_at=tracked_at, **kwargs)

    def _build_errors(self, *args, **kwargs):
        """Build, and return what was printed on stderr."""
        errors = io.StringIO()
        with redirect_stderr(errors):
            self._build(*args, **kwargs)
        return errors.getvalue()

    def _summary(self):
        return json.loads((self.out / "reference/summary.json").read_text(encoding="utf-8"))

    def _crosscheck(self):
        return crosscheck(data_root=self.data_root, out_root=self.out)

    def _discover(self):
        return discover_runs(self.data_root, self.data_root / "00_Config/novel_registry.json")

    def _edit_report(self, **changes):
        report = json.loads(self.report_path.read_text(encoding="utf-8"))
        self.report_path.write_text(json.dumps({**report, **changes}), encoding="utf-8")

    def _git(self, *args, at=""):
        environment = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        if at:
            environment |= {"GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at}
        return subprocess.run(["git", "-C", str(self.data_root), "-c", "commit.gpgsign=false", *args],
                              env=environment, check=True, capture_output=True, text=True).stdout.strip()

    def _commit(self, days_from_run):
        """Commit the tracked files, dated relative to the start of the recorded run."""
        if not (self.data_root / ".git").exists():
            self._git("init", "--quiet")
            (self.data_root / ".gitignore").write_text("**/04_Work/\n**/03_Raw/\n**/05_Output/\n", encoding="utf-8")
        started_at = json.loads(self.report_path.read_text(encoding="utf-8"))["started_at"]
        at = (datetime.fromisoformat(started_at) + timedelta(days=days_from_run)).isoformat()
        self._git("add", "-A")
        self._git("commit", "--quiet", "-m", "fixture", at=at)
        return self._git("rev-parse", "HEAD")

    def _change_glossary_after_the_run(self):
        """Return the commit before the run; today's glossary changes the prompts of ch001 only."""
        commit = self._commit(-1)
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")
        self._commit(1)
        return commit

    def _stored(self):
        """Return the content and the times of everything under the reference folder of the run."""
        return tree_digest(self.reference), snapshot(self.reference)

    @staticmethod
    def _by_id(summary):
        return {chapter["chapter_id"]: chapter for chapter in summary["chapters"]}

    def test_reference_covers_every_recorded_chapter(self):
        summary = self._build()
        self.assertEqual(summary["replayable_chapters"], 2)
        self.assertEqual(summary["replayable_novels"], 1)
        self.assertEqual(summary["replayable_quarantined"], 1)
        self.assertEqual(summary["unreplayable_by_reason"], {})
        self.assertTrue((self.reference / "ch001/staged.md").is_file())
        self.assertTrue((self.reference / "ch002/chapter.json").is_file())
        self.assertEqual(json.loads((self.out / "reference/summary.json").read_text(encoding="utf-8")), summary)
        self.assertEqual(list((self.out / "work").iterdir()), [])

    def test_a_chapter_recorded_by_two_runs_counts_once(self):
        shutil.copytree(self.run_dir, self.runs_dir / "second-run")
        summary = self._build()
        self.assertEqual(len(summary["chapters"]), 4)
        self.assertEqual((summary["replayable_chapters"], summary["replayable_quarantined"]), (2, 1))

    def test_reference_equals_a_replay_of_the_chapter_alone(self):
        self._build()
        for chapter_id in self.fixture.chapter_ids:
            with self.subTest(chapter_id):
                alone = self.tmp / "alone" / chapter_id
                sandbox = build_sandbox(data_root=self.data_root, code_root=ROOT, novel_folder=self.fixture.novel_folder,
                                        chapter_ids=[chapter_id], dest=alone / "ws")
                outcome = replay_chapter(engine=load_engine("novel_engine"), sandbox=sandbox,
                                         trace_dir=self.run_dir / "trace", run_id=self.fixture.run_id,
                                         chapter_id=chapter_id, novel_id=self.fixture.novel_id, out_dir=alone / "out")
                stored = json.loads((self.reference / chapter_id / "chapter.json").read_text(encoding="utf-8"))
                self.assertEqual(stored, outcome.to_dict())

    def test_one_missing_source_does_not_stop_the_other_chapter(self):
        shutil.rmtree(self.novel_root / "03_Raw/ch001")
        summary = self._build()
        by_id = self._by_id(summary)
        self.assertFalse(by_id["ch001"]["replayable"])
        self.assertTrue(by_id["ch002"]["replayable"])
        self.assertEqual(summary["unreplayable_by_reason"], {"engine_blocked:ValueError": 1})

    def test_harness_failure_does_not_stop_the_other_chapter(self):
        failures = (OSError("disk"), subprocess.CalledProcessError(128, ["git"]), KeyError("status"))
        for step in ("build_sandbox", "replay_chapter"):
            original = getattr(reference, step)
            for failure in failures:
                def fail_for_ch001(**kwargs):
                    if "ch001" in (kwargs.get("chapter_id"), *kwargs.get("chapter_ids", ())):
                        raise failure
                    return original(**kwargs)

                with self.subTest(step=step, failure=failure), patch.object(reference, step, fail_for_ch001):
                    by_id = self._by_id(self._build())
                    self.assertEqual(by_id["ch001"]["reason"], f"harness_error:{type(failure).__name__}")
                    self.assertEqual(by_id["ch001"]["error"], str(failure))
                    self.assertTrue(by_id["ch002"]["replayable"])
                    self.assertEqual([path.name for path in (self.reference / "ch001").iterdir()], ["chapter.json"])
                    stored = json.loads((self.reference / "ch001/chapter.json").read_text(encoding="utf-8"))
                    self.assertEqual(stored, by_id["ch001"])
                    self.assertEqual(list((self.out / "work").iterdir()), [])

    def test_a_harness_failure_is_reported_on_stderr_without_its_text(self):
        with patch.object(reference, "replay_chapter", side_effect=OSError("secret text")):
            errors = self._build_errors()
        ids = f"{self.fixture.novel_id} {self.fixture.run_id}"
        self.assertEqual(errors, "".join(f"{ids} {chapter_id}: harness_error:OSError\n" for chapter_id in CHAPTERS))

    def test_a_failed_attempt_never_costs_a_good_entry(self):
        first = self._build()
        before = self._stored()
        original = shutil.copytree

        def no_room_for_the_inputs(source, dest, *args, **kwargs):
            if Path(dest).name == "inputs":
                raise OSError("disk full")
            return original(source, dest, *args, **kwargs)

        def fail_after_writing(**kwargs):
            replay_chapter(**kwargs)
            raise OSError("late")

        for case, broken in {"in the replay": patch.object(reference, "replay_chapter", fail_after_writing),
                             "storing the inputs": patch.object(shutil, "copytree", no_room_for_the_inputs)}.items():
            with self.subTest(case):
                with broken:
                    errors = self._build_errors(replace=True)
                self.assertEqual(errors.count("harness_error:OSError"), 2)
                self.assertEqual(errors.count("the stored entry was kept"), 2)
                self.assertEqual(self._stored(), before)
                self.assertEqual(json.loads((self.out / "reference/summary.json").read_text(encoding="utf-8")),
                                 {**first, "kept_after_failure": 2})

    def test_a_result_that_is_not_replayable_never_costs_a_good_entry(self):
        first = self._build()
        before = self._stored()

        def without_sentinel(**kwargs):
            (kwargs["sandbox"].root / "scripts/sentinel_quality_report.py").unlink()
            return replay_chapter(**kwargs)

        def blocked():  # ch002 never gets as far as the Sentinel, so it is replaced
            with patch.object(reference, "replay_chapter", without_sentinel):
                return self._build_errors(replace=True)

        def no_trace():
            shutil.rmtree(self.run_dir / "trace")
            return self._build_errors(replace=True)

        ids = f"{self.fixture.novel_id} {self.fixture.run_id}"
        for reason, damage, chapter_ids in (("engine_blocked:ProductionGateError", blocked, ["ch001"]),
                                            ("no_trace_folder", no_trace, ["ch001", "ch002"])):
            with self.subTest(reason):
                errors = damage()
                self.assertEqual(errors, "".join(
                    f"{ids} {chapter_id}: {reason}; the stored entry was kept\n" for chapter_id in chapter_ids))
                for chapter_id in chapter_ids:
                    for stored, now in zip(before, self._stored()):
                        self.assertEqual({path: value for path, value in now.items() if path.startswith(chapter_id)},
                                         {path: value for path, value in stored.items() if path.startswith(chapter_id)})
                self.assertEqual(self._summary(), {**first, "kept_after_failure": len(chapter_ids)})
            before = self._stored()

    def _interrupt_the_swap(self, failure):
        """Rebuild while neither the new entry nor the old one can be put in place."""
        original = Path.rename

        def fail_into_place(path, target):
            if Path(target) == self.reference / "ch001":
                raise failure
            return original(path, target)

        errors = io.StringIO()
        with patch.object(Path, "rename", fail_into_place), redirect_stderr(errors):
            if isinstance(failure, OSError):
                self._build(replace=True)
            else:
                with self.assertRaises(KeyboardInterrupt):
                    self._build(replace=True)
        return errors.getvalue()

    def test_a_swap_that_cannot_be_undone_leaves_the_old_entry_aside_until_the_next_build(self):
        aside = self.reference / ".replaced/ch001"
        first = self._build()
        for failure in (OSError("disk"), KeyboardInterrupt()):
            before = tree_digest(self.reference / "ch001"), snapshot(self.reference / "ch001")
            with self.subTest(type(failure).__name__):
                errors = self._interrupt_the_swap(failure)
                self.assertIn(str(aside), errors)
                self.assertFalse((self.reference / "ch001").exists())
                self.assertEqual((tree_digest(aside), snapshot(aside)), before)
                if isinstance(failure, OSError):
                    summary = self._summary()
                    self.assertEqual([item["chapter_id"] for item in summary["chapters"]], ["ch002"])
                    self.assertEqual(summary["kept_after_failure"], 1)
                    self.assertEqual(self._crosscheck()["matched"], 1)
                shutil.move(self.run_dir / "trace", self.tmp / "trace")  # nothing could be replayed again
                self.assertIn("put back", self._build_errors(novels=[]))
                shutil.move(self.tmp / "trace", self.run_dir / "trace")
                self.assertEqual((tree_digest(self.reference / "ch001"), snapshot(self.reference / "ch001")), before)
                self.assertFalse(aside.parent.exists())
                self.assertEqual(self._summary(), first)

    def test_an_entry_left_aside_yields_only_to_a_good_one(self):
        self._build()
        entry, aside = self.reference / "ch001", self.reference / ".replaced/ch001"
        old = tree_digest(entry)
        for case, expected in (("a good entry", None), ("not a good entry", old)):
            with self.subTest(case):
                shutil.copytree(entry, aside)
                (entry / "engine.log").write_text("newer", encoding="utf-8")
                newer = tree_digest(entry)
                if expected:
                    (entry / "chapter.json").write_text("{", encoding="utf-8")
                    (aside / "engine.log").write_text("aside", encoding="utf-8")
                    expected = tree_digest(aside)
                self._build_errors()
                self.assertEqual(tree_digest(entry), expected or newer)
                self.assertFalse(aside.parent.exists())

    def test_a_link_among_the_entries_left_aside_is_left_alone(self):
        self._build()
        outside = self.tmp / "outside"
        shutil.move(self.reference / "ch001", outside / "ch001")
        before = snapshot(outside)
        aside = self.reference / ".replaced"
        aside.symlink_to(outside, target_is_directory=True)
        self.assertIn(str(aside / "ch001"), self._build_errors())
        self.assertEqual(snapshot(outside), before)

    def test_an_entry_that_cannot_be_read_is_left_alone(self):
        self._build()
        before = self._stored()
        entry = self.reference / "ch001"
        for path in (entry / "chapter.json", entry, entry / "inputs", entry / "inputs" / self.fixture.novel_folder):
            for replace in (False, True):
                with self.subTest(path=path.name, replace=replace):
                    mode = path.stat().st_mode
                    path.chmod(0)
                    try:
                        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
                            errors = self._build_errors(replace=replace)
                        summary = self._summary()
                    finally:
                        path.chmod(mode)
                    self.assertNotIn("ch001", [call.kwargs["chapter_id"] for call in replay.call_args_list])
                    self.assertIn("ch001: the stored entry cannot be read (PermissionError); left alone\n", errors)
                    self.assertIn("ch001", self._by_id(summary))
                    self.assertEqual({key: value for key, value in tree_digest(self.reference).items()
                                      if key.startswith("ch001/")},
                                     {key: value for key, value in before[0].items() if key.startswith("ch001/")})

    def test_the_cli_reports_what_this_build_kept_or_could_not_store(self):
        arguments = ["build-reference", "--data-root", str(self.data_root), "--tracked-at", "worktree"]

        def run(*options):
            printed = io.StringIO()
            with redirect_stdout(printed), redirect_stderr(io.StringIO()), \
                    patch.object(reference, "GATE", {"replayable_chapters": 1}):
                return main([*arguments, *options]), printed.getvalue()

        code, printed = run("--replace")
        self.assertEqual(code, 0)
        self.assertIn("kept_after_failure: 0\nnot_stored: 0\n", printed)
        self._edit_report(chapters=[{"chapter_id": "..", "status": "promoted"},
                                    {"chapter_id": "ch002", "status": "quarantined"}])
        for options in ((), ("--replace",)):  # what cannot be stored does not change the exit code
            code, printed = run(*options)
            self.assertEqual(code, 0)
            self.assertIn("kept_after_failure: 0\nnot_stored: 1\n", printed)
        shutil.rmtree(self.run_dir / "trace")
        code, printed = run("--replace")
        self.assertEqual(code, 5)
        self.assertIn("kept_after_failure: 1\nnot_stored: 1\n", printed)
        self.assertEqual(run()[0], 0)
        with patch.object(reference, "GATE", {"replayable_chapters": 9}):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual((main([*arguments, "--replace"]), main(arguments)), (5, 3))

    def test_an_entry_that_cannot_be_put_in_place_leaves_the_old_one(self):
        self._build()
        before = self._stored()
        original = Path.rename
        for failure in (OSError("disk"), KeyboardInterrupt()):
            def fail_into_the_reference(path, target):
                if Path(target).parent == self.reference and path.name == "out":
                    raise failure
                return original(path, target)

            with self.subTest(type(failure).__name__), patch.object(Path, "rename", fail_into_the_reference):
                if isinstance(failure, OSError):
                    self._build_errors(replace=True)
                else:
                    with self.assertRaises(KeyboardInterrupt):
                        self._build(replace=True)
            self.assertEqual(self._stored(), before)

    def test_a_chapter_that_cannot_be_stored_does_not_stop_the_others(self):
        original = Path.rename

        def no_room_for_ch001(path, target):
            if Path(target) == self.reference / "ch001":
                raise OSError("disk")
            return original(path, target)

        with patch.object(Path, "rename", no_room_for_ch001):
            errors = self._build_errors()
        self.assertRegex(errors, r"\A[^\n]* ch001: harness_error:OSError; not stored\n\Z")
        self.assertEqual([path.name for path in self.reference.iterdir()], ["ch002"])

    def test_a_harness_failure_replaces_an_entry_that_was_not_good(self):
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")
        self.assertEqual(self._build()["unreplayable_by_reason"], {"prompt_mismatch:literal_translation": 1})
        with patch.object(reference, "replay_chapter", side_effect=OSError("disk")):
            self.assertEqual(self._build()["unreplayable_by_reason"], {"harness_error:OSError": 1})

    def test_a_harness_failure_without_known_inputs_reads_back_from_disk(self):
        self._edit_report(started_at="")
        self.assertEqual(self._build("run-date")["unreplayable_by_reason"], {"harness_error:ValueError": 2})
        shutil.rmtree(self.run_dir)
        self.assertEqual(self._build()["unreplayable_by_reason"], {"harness_error:ValueError": 2})

    def test_each_sandbox_is_removed_with_its_attempt(self):
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")  # ch001 is tried twice
        self._commit(-1)
        shutil.copytree(self.run_dir, self.runs_dir / "second-run")
        left_over = []

        def look_then_replay(**kwargs):
            own = kwargs["sandbox"].root
            left_over.append([path for name in ("ws", "inputs") for path in (self.out / "work").glob(f"*/*/{name}")
                              if path.parent != own.parent])
            if kwargs["chapter_id"] == "ch001" and len(left_over) == 1:
                raise OSError("disk")
            return replay_chapter(**kwargs)

        with patch.object(reference, "replay_chapter", look_then_replay):
            self._build("auto")
        self.assertEqual(left_over, [[]] * 6)
        self.assertEqual(list((self.out / "work").iterdir()), [])

    def test_unsafe_names_are_recorded_and_not_followed(self):
        victim = self.tmp / "victim"
        victim.mkdir()
        climbing = os.path.relpath(victim, self.reference)
        self._edit_report(chapters=[{"chapter_id": climbing, "status": "promoted"},
                                    {"chapter_id": "..", "status": "promoted"},
                                    {"chapter_id": "ch002", "status": "quarantined"}])
        shutil.copytree(self.run_dir, self.runs_dir / "-unsafe run")
        before = snapshot(self.tmp)
        with patch.object(reference, "build_sandbox", wraps=build_sandbox) as build:
            errors = self._build_errors()
        summary = json.loads((self.out / "reference/summary.json").read_text(encoding="utf-8"))
        self.assertEqual([call.kwargs["chapter_ids"] for call in build.call_args_list], [["ch002"]])
        # No folder can be named after them, so the message is all there is.
        self.assertEqual([line.endswith(": harness_error:ValueError; not stored") for line in errors.splitlines()],
                         [True] * 5)
        self.assertEqual([item["chapter_id"] for item in summary["chapters"]], ["ch002"])
        self.assertEqual(summary["replayable_chapters"], 1)
        self.assertTrue(victim.is_dir())
        self.assertEqual({path.name for path in self.reference.parent.iterdir()}, {self.fixture.run_id})
        self.assertEqual({path.name for path in self.reference.iterdir()}, {"ch002"})
        self.assertEqual({path: value for path, value in snapshot(self.tmp).items() if path in before}, before)

    def test_a_registered_folder_that_climbs_is_refused(self):
        climbing = f"../{self.data_root.name}/{self.fixture.novel_folder}"
        (self.data_root / "00_Config/novel_registry.json").write_text(
            json.dumps({"novels": [{"slug": self.fixture.novel_id, "folder": climbing}]}), encoding="utf-8")
        with patch.object(reference, "build_sandbox") as build:
            self.assertEqual(self._build()["unreplayable_by_reason"], {"harness_error:ValueError": 2})
        build.assert_not_called()

    def test_links_out_of_the_output_folder_are_refused(self):
        outside = self.tmp / "outside"
        (outside / "ch001").mkdir(parents=True)
        (outside / "ch001/keep.txt").write_text("keep", encoding="utf-8")
        self.reference.parent.mkdir(parents=True)
        self.reference.symlink_to(outside, target_is_directory=True)
        errors = self._build_errors()
        self.assertEqual(errors.count(": harness_error:ValueError; not stored\n"), 2)
        self.assertEqual(list(snapshot(outside)), ["ch001/keep.txt"])

        shutil.rmtree(self.out)
        self.out.mkdir()
        for name in ("work", "reference"):
            with self.subTest(name):
                (self.out / name).symlink_to(outside, target_is_directory=True)
                with self.assertRaises(ValueError):
                    self._build()
                (self.out / name).unlink()
        self.assertEqual(list(snapshot(outside)), ["ch001/keep.txt"])

    def test_failed_sandbox_removal_is_not_hidden(self):
        with patch.object(os, "rmdir", side_effect=PermissionError), self.assertRaises(PermissionError):
            self._build()

    def test_auto_falls_back_to_the_run_date_commit(self):
        commit = self._change_glossary_after_the_run()
        by_id = self._by_id(self._build("auto"))
        self.assertTrue(by_id["ch001"]["replayable"], by_id["ch001"]["reason"])
        self.assertEqual((by_id["ch001"]["inputs"], by_id["ch002"]["inputs"]), (commit, "worktree"))
        stored = json.loads((self.reference / "ch001/chapter.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["inputs"], commit)
        self.assertEqual((self.reference / "ch001/staged.md").read_bytes(),
                         (self.run_dir / "_staged_output/ch001/ch001.md").read_bytes())

    def test_auto_retries_a_blocked_engine_and_a_harness_error_from_the_commit(self):
        prompt = self.data_root / "prompts/lean/literal_translation.md"
        link = self.novel_root / "01_Glossary/nowhere.md"
        commit = self._commit(-1)

        def drop_prompt():
            prompt.unlink()

        def plant_link():  # untracked; build_sandbox refuses today's files because of it
            self._git("checkout", "--", str(prompt.relative_to(self.data_root)))
            link.symlink_to("gone.md")

        for reason, damage in (("engine_blocked:", drop_prompt), ("harness_error:", plant_link)):
            damage()
            with self.subTest(reason):
                by_id = self._by_id(self._build("worktree", replace=True))
                self.assertTrue(by_id["ch001"]["reason"].startswith(reason), by_id["ch001"]["reason"])
                by_id = self._by_id(self._build("auto"))
                for chapter_id in self.fixture.chapter_ids:
                    self.assertEqual((by_id[chapter_id]["replayable"], by_id[chapter_id]["inputs"]), (True, commit))
            shutil.rmtree(self.reference)

    def test_auto_keeps_the_first_result_when_the_second_is_no_better(self):
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")
        self._commit(-1)
        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
            summary = self._build("auto")
        self.assertEqual([call.kwargs["chapter_id"] for call in replay.call_args_list], ["ch001", "ch001", "ch002"])
        self.assertEqual(summary["unreplayable_by_reason"], {"prompt_mismatch:literal_translation": 1})
        stored = json.loads((self.reference / "ch001/chapter.json").read_text(encoding="utf-8"))
        self.assertEqual((self._by_id(summary)["ch001"]["inputs"], stored["inputs"]), ("worktree", "worktree"))

    def test_auto_without_a_usable_commit_keeps_the_first_result(self):
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")
        for case in ("not a repository", "no commit before the run", "unreadable start time"):
            if case == "no commit before the run":
                self._commit(1)
            elif case == "unreadable start time":
                self._edit_report(started_at="")
            with self.subTest(case):
                ch001 = self._by_id(self._build("auto"))["ch001"]
                self.assertEqual((ch001["inputs"], ch001["reason"]),
                                 ("worktree", "prompt_mismatch:literal_translation#0"))

    def test_auto_does_not_retry_what_another_commit_cannot_fix(self):
        self._commit(-1)
        shutil.rmtree(self.run_dir / "trace")
        for reason in ("no_trace_folder", "no_trace_records"):
            with self.subTest(reason), patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
                self.assertEqual(self._build("auto")["unreplayable_by_reason"], {reason: 2})
                self.assertEqual(replay.call_count, 2)
            (self.run_dir / "trace").mkdir(exist_ok=True)

    def test_run_date_forces_the_commit(self):
        commit = self._change_glossary_after_the_run()
        self.assertEqual({chapter["inputs"] for chapter in self._build("run-date")["chapters"]}, {commit})
        self._edit_report(started_at="")
        self.assertEqual(self._build_errors("run-date", replace=True).count("harness_error:ValueError"), 2)

    def test_unknown_tracked_at_is_refused(self):
        with self.assertRaises(ValueError):
            self._build("yesterday")

    def test_novels_limits_what_is_attempted_and_not_what_is_listed(self):
        second = add_second_novel(self.fixture)
        self.assertEqual({item["novel_id"] for item in self._build(novels=[second])["chapters"]}, {second})
        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
            summary = self._build(novels=[self.fixture.novel_id], replace=True)
        self.assertEqual({call.kwargs["novel_id"] for call in replay.call_args_list}, {self.fixture.novel_id})
        self.assertEqual({item["novel_id"] for item in summary["chapters"]}, {self.fixture.novel_id, second})
        self.assertEqual((len(summary["chapters"]), summary["replayable_novels"], summary["replayable_chapters"]),
                         (4, 2, 4))

    def test_an_unknown_novel_is_rejected_before_anything_is_deleted(self):
        self._build()
        before = snapshot(self.out)
        printed, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(printed), redirect_stderr(errors):
            code = main(["build-reference", "--data-root", str(self.data_root), "--replace",
                         "--novel", self.fixture.novel_id, "--novel", "another-novel"])
        self.assertEqual((code, printed.getvalue()), (2, ""))
        self.assertRegex(errors.getvalue(), r"\Aerror: [^\n]*another-novel[^\n]*\n\Z")
        self.assertEqual(snapshot(self.out), before)

    def test_refuses_a_reference_set_built_by_another_engine(self):
        self._build()
        self._crosscheck()
        whole = self.out / "reference"
        built = tree_digest(whole)
        mark_built_by(whole, "novel_pipeline")
        self.assertNotEqual(tree_digest(whole), built)
        shutil.rmtree(self.out / "work")

        def only_one_is_foreign():
            mark_built_by(whole, "novel_engine")
            mark_built_by(self.reference / "ch002", "novel_pipeline")

        def the_other_cannot_be_read():
            (self.reference / "ch001/chapter.json").write_text("{", encoding="utf-8")

        def it_lacks_a_field():  # no comparison can use it, but it is still not ours
            path = self.reference / "ch002/chapter.json"
            entry = json.loads(path.read_text(encoding="utf-8"))
            del entry["served"]
            path.write_text(json.dumps(entry), encoding="utf-8")

        def it_was_left_aside():
            mark_built_by(self.reference / "ch002", "novel_pipeline")
            shutil.move(self.reference / "ch002", self.reference / ".replaced/ch002")

        for case, change in {"every entry": lambda: None, "one entry": only_one_is_foreign,
                             "beside an unreadable one": the_other_cannot_be_read,
                             "an unusable entry": it_lacks_a_field, "left aside": it_was_left_aside}.items():
            change()
            before = tree_digest(self.out), snapshot(self.out)
            for options in ({}, {"replace": True}, {"novels": []}):
                with self.subTest(case, **options):
                    with self.assertRaises(reference.ForeignReferenceError) as caught:
                        self._build(**options)
                    self.assertIn("novel_pipeline", str(caught.exception))
                    self.assertIn("--out", str(caught.exception))
                    self.assertEqual((tree_digest(self.out), snapshot(self.out)), before)
                    self.assertFalse((self.out / "work").exists())

    def test_command_reports_a_foreign_reference_without_a_traceback(self):
        self._build()
        mark_built_by(self.out / "reference", "novel_pipeline")
        before = tree_digest(self.out), snapshot(self.out)
        for options in ((), ("--replace",)):
            printed, errors = io.StringIO(), io.StringIO()
            with self.subTest(options), redirect_stdout(printed), redirect_stderr(errors):
                code = main(["build-reference", "--data-root", str(self.data_root), *options])
            self.assertEqual((code, printed.getvalue()), (2, ""))
            self.assertRegex(errors.getvalue(), r"\Aerror: [^\n]*novel_pipeline[^\n]*--out[^\n]*\n\Z")
            self.assertNotIn("Traceback", errors.getvalue())
            self.assertEqual((tree_digest(self.out), snapshot(self.out)), before)

    def test_a_replayable_chapter_stores_exactly_its_inputs(self):
        original = reference.replay_chapter

        def engine_that_changes_its_inputs(**kwargs):
            write_glossary_term(kwargs["sandbox"].novel_root / "01_Glossary", "moon", "จันทร์")
            return original(**kwargs)

        with patch.object(reference, "replay_chapter", engine_that_changes_its_inputs):
            self._build()
        for chapter_id in self.fixture.chapter_ids:
            with self.subTest(chapter_id):
                sandbox = build_sandbox(data_root=self.data_root, code_root=ROOT, novel_folder=self.fixture.novel_folder,
                                        chapter_ids=[chapter_id], dest=self.tmp / "expected" / chapter_id)
                expected = {path: digest for path, digest in tree_digest(sandbox.root).items()
                            if path.partition("/")[0] not in ("scripts", "00_Config")}
                self.assertEqual(tree_digest(self.reference / chapter_id / "inputs"), expected)
                self.assertIn(f"{self.fixture.novel_folder}/03_Raw/{chapter_id}/source.json", expected)
                self.assertTrue(any(path.startswith("prompts/lean/") for path in expected))

    def test_inputs_restored_from_a_commit_are_stored(self):
        self._change_glossary_after_the_run()
        self._build("auto")
        glossaries = {chapter_id: {path.name for path in (
            self.reference / chapter_id / "inputs" / self.fixture.novel_folder / "01_Glossary").iterdir()}
            for chapter_id in self.fixture.chapter_ids}
        self.assertEqual(glossaries, {"ch001": {"keeper.md"}, "ch002": {"keeper.md", "lantern.md"}})

    def test_links_in_the_data_root_are_stored_as_files(self):
        glossary = self.novel_root / "01_Glossary"
        (glossary / "keeper.md").rename(glossary / "real.txt")
        (glossary / "keeper.md").symlink_to("real.txt")
        nowhere = glossary / "nowhere.txt"
        nowhere.symlink_to("gone.txt")
        self._commit(-1)
        nowhere.unlink()  # today's files are copied by build_sandbox, which refuses such a link
        for tracked_at in ("worktree", "run-date"):
            with self.subTest(tracked_at):
                self.assertEqual(self._build(tracked_at, replace=True)["replayable_chapters"], 2)
                stored = self.reference / "ch001/inputs" / self.fixture.novel_folder / "01_Glossary/keeper.md"
                self.assertFalse(stored.is_symlink())
                self.assertEqual(stored.read_bytes(), (glossary / "real.txt").read_bytes())
                self.assertFalse((stored.parent / "nowhere.txt").is_symlink())

    def test_an_unreplayable_chapter_stores_no_inputs(self):
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")
        by_id = self._by_id(self._build())
        self.assertEqual((by_id["ch001"]["replayable"], by_id["ch002"]["replayable"]), (False, True))
        self.assertTrue((self.reference / "ch001/chapter.json").is_file())
        self.assertFalse((self.reference / "ch001/inputs").exists())
        self.assertTrue((self.reference / "ch002/inputs").is_dir())

    def test_a_rebuild_keeps_replayable_entries_unless_told_to_replace_them(self):
        first = self._build()
        before = self._stored()
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")  # ch001 no longer replays
        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
            self.assertEqual(self._build(), first)
        replay.assert_not_called()
        self.assertEqual(self._stored(), before)

        summary = self._build(replace=True)
        self.assertEqual((summary["replayable_chapters"], summary["kept_after_failure"]), (2, 1))
        self.assertEqual(tree_digest(self.reference / "ch001/inputs"),
                         {path.removeprefix("ch001/inputs/"): digest for path, digest in before[0].items()
                          if path.startswith("ch001/inputs/")})
        self.assertIn(f"{self.fixture.novel_folder}/01_Glossary/lantern.md",
                      tree_digest(self.reference / "ch002/inputs"))

    def test_the_cli_replaces_entries_only_when_asked(self):
        self._build()
        arguments = ["build-reference", "--data-root", str(self.data_root), "--tracked-at", "worktree"]
        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay, redirect_stdout(io.StringIO()):
            main(arguments)
            self.assertEqual(replay.call_count, 0)
            main([*arguments, "--replace"])
            self.assertEqual(replay.call_count, 2)

    def test_a_rebuild_attempts_only_the_entries_that_are_not_usable(self):
        def plant_link():
            (self.reference / "ch001/inputs/link").symlink_to(self.tmp)

        def without_logs():  # a log names the temporary sandbox
            return {path: digest for path, digest in tree_digest(self.reference).items()
                    if not path.endswith("/engine.log")}

        entry = self.reference / "ch001"
        damages = {
            "no entry": lambda: shutil.rmtree(entry),
            "no inputs": lambda: shutil.rmtree(entry / "inputs"),
            "inputs without a novel": lambda: shutil.rmtree(entry / "inputs" / self.fixture.novel_folder),
            "a link in the inputs": plant_link,
            "unreadable outcome": lambda: (entry / "chapter.json").write_text("{", encoding="utf-8"),
        }
        self._build()
        expected = without_logs()
        for case, damage in damages.items():
            damage()
            with self.subTest(case), patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
                self.assertEqual(self._build()["replayable_chapters"], 2)
                self.assertEqual([call.kwargs["chapter_id"] for call in replay.call_args_list], ["ch001"])
                self.assertEqual(without_logs(), expected)

    def test_a_chapter_that_was_not_replayable_is_attempted_again(self):
        lantern = self.novel_root / "01_Glossary/lantern.md"
        write_glossary_term(lantern.parent, "lantern", "โคมไฟ")
        self.assertEqual(self._build()["replayable_chapters"], 1)
        lantern.unlink()
        self.assertEqual(self._build()["replayable_chapters"], 2)

    def test_an_interrupted_build_leaves_no_summary_and_can_be_continued(self):
        def interrupted(**kwargs):
            if kwargs["chapter_id"] == "ch002":
                raise KeyboardInterrupt
            return replay_chapter(**kwargs)

        def interrupted_build(**options):
            with patch.object(reference, "replay_chapter", interrupted), self.assertRaises(KeyboardInterrupt):
                self._build(**options)
            self.assertFalse((self.out / "reference/summary.json").exists())
            self.assertEqual(list((self.out / "work").iterdir()), [])

        complete = self._build()
        ch002 = tree_digest(self.reference / "ch002"), snapshot(self.reference / "ch002")
        interrupted_build(replace=True)
        self.assertEqual((tree_digest(self.reference / "ch002"), snapshot(self.reference / "ch002")), ch002)
        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
            self.assertEqual(self._build(), complete)
        replay.assert_not_called()

        shutil.rmtree(self.reference)
        interrupted_build()
        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
            self.assertEqual(self._build(), complete)
        self.assertEqual([call.kwargs["chapter_id"] for call in replay.call_args_list], ["ch002"])

    def test_entries_of_a_run_that_is_gone_are_kept_and_listed(self):
        first = self._build()
        before = self._stored()
        shutil.rmtree(self.run_dir)
        for replace in (False, True):
            with self.subTest(replace=replace):
                self.assertEqual(self._build(replace=replace), first)
                self.assertEqual(self._stored(), before)

    def test_an_unreadable_entry_of_a_run_that_is_gone_is_listed(self):
        self._build()
        shutil.rmtree(self.run_dir)
        (self.reference / "ch001/chapter.json").write_text("{", encoding="utf-8")
        summary = self._build()
        self.assertEqual(summary["unreplayable_by_reason"], {"entry_unreadable": 1})
        self.assertEqual([(item["chapter_id"], item["replayable"]) for item in summary["chapters"]],
                         [("ch001", False), ("ch002", True)])

    def test_summary_does_not_carry_text_quoted_by_an_error(self):
        summary = self._build()
        stored = json.loads((self.reference / "ch002/chapter.json").read_text(encoding="utf-8"))
        self.assertIn("meaning changed", stored["error"])
        self.assertNotIn("meaning changed", json.dumps(summary, ensure_ascii=False))
        self.assertRegex(self._by_id(summary)["ch002"]["error"], r"^ChapterQualityError \[sha256 [0-9a-f]{64}\]$")

    def test_gate_reports_each_unmet_threshold(self):
        self.assertEqual(
            len(gate({"replayable_chapters": 19, "replayable_novels": 2, "replayable_quarantined": 0})), 3)
        self.assertEqual(gate({"replayable_chapters": 20, "replayable_novels": 3, "replayable_quarantined": 1}), [])

    def test_crosscheck_ignores_line_ending_style_only(self):
        self._build()
        recorded = self.run_dir / "_staged_output/ch001/ch001.md"
        recorded.write_bytes(recorded.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        result = self._crosscheck()
        self.assertEqual(result, {"matched": 2, "differs": [], "no_recorded_file": []})
        self.assertEqual(json.loads((self.out / "reference/crosscheck.json").read_text(encoding="utf-8")), result)

    def test_crosscheck_reports_a_real_difference(self):
        self._build()
        with (self.run_dir / "_staged_output/ch001/ch001.md").open("a", encoding="utf-8") as recorded:
            recorded.write("more")
        ids = {"novel_id": self.fixture.novel_id, "run_id": self.fixture.run_id}
        self.assertEqual(self._crosscheck()["differs"], [{**ids, "chapter_id": "ch001", "kind": "staged"}])
        self._edit_report(chapters=[{"chapter_id": "ch001", "status": "promoted"},
                                    {"chapter_id": "ch002", "status": "promoted"}])
        result = self._crosscheck()
        self.assertEqual([(item["chapter_id"], item["kind"]) for item in result["differs"]],
                         [("ch001", "staged"), ("ch002", "status")])
        self.assertEqual(result["matched"], 0)

    def test_crosscheck_lists_a_missing_recorded_file(self):
        self._build()
        (self.run_dir / "_staged_output/ch001/ch001.md").unlink()
        result = self._crosscheck()
        self.assertEqual([item["chapter_id"] for item in result["no_recorded_file"]], ["ch001"])
        self.assertEqual((result["matched"], result["differs"]), (1, []))
        shutil.rmtree(self.run_dir)
        result = self._crosscheck()
        self.assertEqual((result["matched"], result["differs"], len(result["no_recorded_file"])), (0, [], 2))

    def test_a_build_removes_the_crosscheck_of_the_earlier_set(self):
        self._build()
        self._crosscheck()
        self._build()
        self.assertFalse((self.out / "reference/crosscheck.json").exists())

    def test_crosscheck_refuses_links_in_the_reference(self):
        self._build()
        moved = self.tmp / "moved"
        ids = {"novel_id": self.fixture.novel_id, "run_id": self.fixture.run_id}
        refused = {**ids, "chapter_id": "ch001", "kind": "harness_error", "error_type": "ValueError"}
        for path in (self.reference / "ch001/staged.md", self.reference / "ch001"):
            with self.subTest(path.name):
                path.rename(moved)
                path.symlink_to(moved, target_is_directory=moved.is_dir())
                self.assertEqual(self._crosscheck(), {"matched": 1, "differs": [refused], "no_recorded_file": []})
                path.unlink()
                moved.rename(path)
        result = self._crosscheck()
        self.assertEqual(result["matched"], 2)

        written = self.out / "reference/crosscheck.json"
        written.rename(moved)
        written.symlink_to(moved)
        before = snapshot(self.tmp)["moved"]
        self._crosscheck()
        self.assertFalse(written.is_symlink())
        self.assertEqual(snapshot(self.tmp)["moved"], before)

        whole = self.out / "reference"
        whole.rename(self.tmp / "whole")
        whole.symlink_to(self.tmp / "whole", target_is_directory=True)
        before = snapshot(self.tmp / "whole")
        with self.assertRaises(ValueError):
            self._crosscheck()
        self.assertEqual(snapshot(self.tmp / "whole"), before)

    def test_experiment_runs_are_not_discovered(self):
        self.assertEqual([run.run_id for run in self._discover()], [self.fixture.run_id])
        self._edit_report(mode="experiment")
        self.assertEqual(self._discover(), [])

    def test_discovery_reads_the_report_and_skips_unusable_ones(self):
        for name, content in (("bad-json", b"{"), ("bad-utf8", b"\xff"), ("not-an-object", b"[]")):
            (self.runs_dir / name).mkdir()
            (self.runs_dir / name / "lean_run_report.json").write_bytes(content)
        errors = io.StringIO()
        with redirect_stderr(errors):
            (run,) = self._discover()
        folder = f"{self.fixture.novel_folder}/04_Work/_lean_runs"
        self.assertEqual(errors.getvalue(), "".join(
            f"skipped, not a readable run report: {folder}/{name}/lean_run_report.json\n"
            for name in ("bad-json", "bad-utf8", "not-an-object")))
        self.assertEqual((run.novel_folder, run.novel_id, run.run_dir),
                         (self.fixture.novel_folder, self.fixture.novel_id, self.run_dir))
        self.assertTrue(run.started_at)
        self.assertEqual([(chapter["chapter_id"], chapter["status"]) for chapter in run.chapters],
                         [("ch001", "promoted"), ("ch002", "quarantined")])
        self.assertEqual([set(chapter) for chapter in run.chapters], [{"chapter_id", "status", "error"}] * 2)

    def test_build_reference_leaves_the_data_root_untouched_outside_out_root(self):
        self._change_glossary_after_the_run()
        before = snapshot(self.data_root, skip=self.out)
        self._build("auto")
        self._crosscheck()
        self.assertEqual(snapshot(self.data_root, skip=self.out), before)

    def test_cli_reports_the_gate_without_chapter_text(self):
        printed = io.StringIO()
        arguments = ["--data-root", str(self.data_root)]
        with redirect_stdout(printed):
            self.assertEqual(main(["build-reference", *arguments, "--tracked-at", "worktree"]), 3)
            with patch.object(reference, "GATE", {"replayable_chapters": 2}):
                self.assertEqual(main(["build-reference", *arguments, "--novel", self.fixture.novel_id]), 0)
            self.assertEqual(main(["crosscheck", *arguments]), 0)
        self.assertTrue((self.out / "reference/crosscheck.json").is_file())
        for expected in ("replayable_chapters: 2", "replayable_novels: 1", "replayable_quarantined: 1",
                         "unreplayable_by_reason: {}", "gate: not met", "gate: met", "matched: 2"):
            self.assertIn(expected, printed.getvalue())
        for chapter in CHAPTERS.values():
            for text in (chapter["thai"], chapter["source"], chapter["qa"], chapter["thai_title"]):
                self.assertNotIn(text.split("\n")[0], printed.getvalue())


if __name__ == "__main__":
    unittest.main()
