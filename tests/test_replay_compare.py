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

from novel_engine.prompts import PromptStore
from novel_engine.replay import reference
from novel_engine.replay.__main__ import main
from novel_engine.replay.compare import COMPARED_KEYS, compare_candidate
from novel_engine.replay.engines import load_engine
from novel_engine.replay.reference import build_reference
from novel_engine.run import chapter
from tests.replay_fixture import (
    CHAPTERS, add_second_novel, build_recorded_fixture, mark_built_by, write_glossary_term)
from tests.support import ROOT, snapshot, tree_digest


class CompareTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()
        self.out = self.tmp / "out"
        self.fixture = build_recorded_fixture(self.tmp / "data", load_engine("novel_engine"))
        self.data_root = self.fixture.data_root
        self.novel_root = self.data_root / self.fixture.novel_folder
        self.run_dir = self.novel_root / "04_Work/_lean_runs" / self.fixture.run_id
        self.reference = self.out / "reference" / self.fixture.novel_id / self.fixture.run_id
        self.candidate = self.out / "candidate" / self.fixture.novel_id / self.fixture.run_id
        self._build()
        mark_built_by(self.out / "reference", "novel_pipeline")  # the set this command exists for

    def _build(self, tracked_at="worktree", novels=None, replace=False):
        summary = build_reference(
            data_root=self.data_root, code_root=ROOT, out_root=self.out, tracked_at=tracked_at, novels=novels,
            replace=replace)
        # Counted from the files the builder left, before a test damages any of them.
        self.replayable_on_disk = sum(
            json.loads(path.read_text(encoding="utf-8"))["replayable"]
            for path in (self.out / "reference").rglob("chapter.json"))
        return summary

    def _compare(self, *, expected=None, **options):
        """Compare, and check what must hold for every comparison."""
        summary = compare_candidate(data_root=self.data_root, code_root=ROOT, out_root=self.out, **options)
        self.assertEqual(summary["compared"], self.replayable_on_disk if expected is None else expected)
        self.assertEqual(summary["matched"] + len(summary["mismatches"]), summary["compared"])
        self.assertEqual(json.loads((self.out / "candidate/summary.json").read_text(encoding="utf-8")), summary)
        self.assertEqual(list((self.out / "work").iterdir()), [])
        return summary

    def _main(self, *arguments):
        printed = io.StringIO()
        with redirect_stdout(printed):
            code = main(["compare", "--data-root", str(self.data_root), "--out", str(self.out), *arguments])
        return code, printed.getvalue()

    def _plant_stale_candidate(self, *chapter_ids):
        """Leave what an earlier comparison would have left for the chapters."""
        for chapter_id in chapter_ids or self.fixture.chapter_ids:
            (self.candidate / chapter_id).mkdir(parents=True, exist_ok=True)
            (self.candidate / chapter_id / "chapter.json").write_text("{}", encoding="utf-8")

    def _mismatch(self, chapter_id, keys, **more):
        return {"novel_id": self.fixture.novel_id, "run_id": self.fixture.run_id, "chapter_id": chapter_id,
                "keys": keys, **more}

    @staticmethod
    def _edit_json(path, **changes):
        payload = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**payload, **changes}, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def _changed_output():
        original = chapter.assemble_chapter_markdown
        return patch.object(chapter, "assemble_chapter_markdown", lambda *a, **k: original(*a, **k) + " ")

    @staticmethod
    def _changed_prompt():
        original = PromptStore.render
        return patch.object(PromptStore, "render", lambda *a, **k: original(*a, **k) + " ")

    def _commit(self, days_from_run):
        """Commit the tracked files, dated relative to the start of the recorded run."""
        started_at = json.loads((self.run_dir / "lean_run_report.json").read_text(encoding="utf-8"))["started_at"]
        at = (datetime.fromisoformat(started_at) + timedelta(days=days_from_run)).isoformat()
        environment = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                       "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at}

        def git(*args):
            return subprocess.run(["git", "-C", str(self.data_root), "-c", "commit.gpgsign=false", *args],
                                  env=environment, check=True, capture_output=True, text=True).stdout.strip()

        if not (self.data_root / ".git").exists():
            git("init", "--quiet")
            (self.data_root / ".gitignore").write_text("**/04_Work/\n**/03_Raw/\n**/05_Output/\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "--quiet", "-m", "fixture")
        return git("rev-parse", "HEAD")

    def test_new_engine_matches_the_reference(self):
        summary = self._compare()
        self.assertEqual((summary["compared"], summary["matched"], summary["mismatches"]), (2, 2, []))
        self.assertEqual((self.candidate / "ch001/staged.md").read_bytes(),
                         (self.reference / "ch001/staged.md").read_bytes())
        for chapter_id in self.fixture.chapter_ids:
            stored = json.loads((self.candidate / chapter_id / "chapter.json").read_text(encoding="utf-8"))
            self.assertEqual((stored["engine"], stored["replayable"]), ("novel_engine", True))
            self.assertTrue(stored["served"])

    def test_a_one_character_output_change_is_reported(self):
        with self._changed_output():
            summary = self._compare()
        self.assertEqual(summary["mismatches"][0], self._mismatch("ch001", ["staged_sha256"]))

    def test_a_changed_prompt_is_reported_as_a_mismatch_not_skipped(self):
        with self._changed_prompt():
            summary = self._compare()
        self.assertEqual((summary["compared"], summary["matched"]), (2, 0))
        for mismatch in summary["mismatches"]:
            self.assertLessEqual({"replayable", "reason", "served"}, set(mismatch["keys"]))

    def test_each_compared_key_is_reported_on_its_own(self):
        path = self.reference / "ch002/chapter.json"
        original = path.read_text(encoding="utf-8")
        stored = json.loads(original)
        changes = {"reason": "other", "served": [{**stored["served"][0], "model": "other"}, *stored["served"][1:]],
                   "staged_sha256": "0" * 64, "status": "promoted", "error": stored["error"] + ".",
                   "sentinel_counts": {"other": 1}}
        self.assertEqual({"replayable", *changes}, set(COMPARED_KEYS))
        for key, value in changes.items():
            with self.subTest(key):
                path.write_text(json.dumps({**stored, key: value}), encoding="utf-8")
                self.assertEqual(self._compare()["mismatches"], [self._mismatch("ch002", [key])])

    def test_empty_reference_fails(self):
        empty_root, empty_out = self.tmp / "empty", self.tmp / "empty-out"
        empty_root.mkdir()
        printed = io.StringIO()
        with redirect_stdout(printed):
            self.assertEqual(main(["compare", "--data-root", str(empty_root), "--out", str(empty_out)]), 4)
        self.assertIn("compared: 0\n", printed.getvalue())
        self.assertIn("reference summary: missing or unreadable\n", printed.getvalue())
        self.assertFalse((empty_out / "reference").exists())

    def test_without_a_replayable_chapter_an_earlier_verdict_is_replaced(self):
        self.assertEqual(self._main()[0], 0)
        shutil.rmtree(self.run_dir / "trace")
        shutil.rmtree(self.reference)  # a good entry would be kept
        self._build()
        self.assertEqual(self._main(), (4, "engine: novel_engine\nreference engines: none\n"
                                           "compared: 0\nmatched: 0\nmismatches: 0\n"))
        self.assertEqual(self._compare(), {"engine": "novel_engine", "reference_engines": [],
                                           "compared": 0, "matched": 0, "mismatches": []})

    def test_an_unreadable_summary_fails_with_a_message(self):
        self.assertEqual(self._main()[0], 0)
        summary_path = self.out / "reference/summary.json"
        listed = json.loads(summary_path.read_text(encoding="utf-8"))["chapters"]
        no_verdict = {key: value for key, value in listed[0].items() if key != "replayable"}
        shapes = ({}, [], {"chapters": None}, {"chapters": ["ch001"]}, {"chapters": [no_verdict]},
                  {"chapters": [{**listed[0], "chapter_id": None}, listed[1]]})
        for content in ("{", *map(json.dumps, shapes), None):
            with self.subTest(content=content):
                if content is None:
                    summary_path.unlink()
                else:
                    summary_path.write_text(content, encoding="utf-8")
                code, printed = self._main()
                self.assertEqual(code, 4)
                self.assertIn("reference summary: missing or unreadable\n", printed)
                self.assertEqual([item["keys"] for item in self._compare()["mismatches"]], [["not_in_summary"]] * 2)

    def test_a_build_limited_to_one_novel_keeps_the_comparison_complete(self):
        mark_built_by(self.out / "reference", "novel_engine")  # or it could not be built again
        second = add_second_novel(self.fixture)
        self._build(novels=[second])
        self.assertEqual(self.replayable_on_disk, 4)
        self.assertEqual(self._compare(allow_same_engine=True)["mismatches"], [])
        self._build(novels=[self.fixture.novel_id], replace=True)
        self.assertEqual((self.replayable_on_disk, self._compare(allow_same_engine=True)["mismatches"]), (4, []))

    def test_a_glossary_edited_after_the_build_changes_nothing(self):
        mark_built_by(self.out / "reference", "novel_engine")  # or it could not be built again
        before = tree_digest(self.reference), snapshot(self.reference)
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")  # changes the prompts of ch001
        self.assertEqual(self._compare(allow_same_engine=True)["matched"], 2)
        self._build()
        self.assertEqual((tree_digest(self.reference), snapshot(self.reference)), before)
        self.assertEqual(self._compare(allow_same_engine=True)["matched"], 2)

    def test_the_novel_files_of_the_data_root_are_not_needed(self):
        for name in (".system", "01_Glossary", "03_Raw"):
            shutil.rmtree(self.novel_root / name)
        shutil.rmtree(self.data_root / "prompts")
        self.assertEqual(self._compare()["matched"], 2)

    def test_a_reference_chapter_without_usable_inputs_is_a_mismatch(self):
        inputs = self.reference / "ch001/inputs"
        steps = {"no novel in it": lambda: shutil.rmtree(inputs / self.fixture.novel_folder),
                 "missing": lambda: shutil.rmtree(inputs),
                 "a file": lambda: inputs.write_text("", encoding="utf-8"),
                 "of a run that is gone": lambda: shutil.rmtree(self.run_dir)}
        for case, damage in steps.items():
            damage()
            self._plant_stale_candidate()
            with self.subTest(case):
                self.assertEqual(self._compare()["mismatches"][0], self._mismatch("ch001", ["inputs_missing"]))
                self.assertFalse((self.candidate / "ch001").exists())
                code, printed = self._main()
                self.assertEqual(code, 4)
                self.assertIn("ch001: inputs_missing\n", printed)

    def test_links_in_the_stored_inputs_are_refused(self):
        inputs = self.reference / "ch001/inputs"
        glossary = inputs / self.fixture.novel_folder / "01_Glossary"
        moved = self.tmp / "moved"
        expected = [self._mismatch("ch001", ["harness_error"], error_type="ValueError")]
        for path in (glossary / "keeper.md", glossary, inputs / self.fixture.novel_folder, inputs):
            with self.subTest(path.name):
                is_folder = path.is_dir()
                path.rename(moved)
                path.symlink_to(moved, target_is_directory=is_folder)
                self._plant_stale_candidate("ch001")
                self.assertEqual(self._compare()["mismatches"], expected)
                self.assertFalse((self.candidate / "ch001").exists())
                path.unlink()
                moved.rename(path)
        self.assertEqual(self._compare()["mismatches"], [])

    def test_code_files_among_the_stored_inputs_are_not_used(self):
        for name in ("scripts", "00_Config"):
            folder = self.reference / "ch001/inputs" / name
            folder.mkdir()
            (folder / "planted.py").write_text("raise SystemExit", encoding="utf-8")
        with patch.object(reference, "replay_chapter", wraps=reference.replay_chapter) as replay, \
                patch.object(shutil, "rmtree"):
            compare_candidate(data_root=self.data_root, code_root=ROOT, out_root=self.out)
        for call in replay.call_args_list:
            for name in ("scripts", "00_Config"):
                self.assertFalse((call.kwargs["sandbox"].root / name / "planted.py").exists())
                self.assertTrue(any((call.kwargs["sandbox"].root / name).iterdir()))

    def test_a_chapter_the_summary_leaves_out_is_a_mismatch(self):
        summary_path = self.out / "reference/summary.json"
        chapters = json.loads(summary_path.read_text(encoding="utf-8"))["chapters"]
        path = self.reference / "ch001/chapter.json"
        for case, listed in {"absent": chapters[1:],
                             "listed as not replayable": [{**chapters[0], "replayable": False}, chapters[1]]}.items():
            self._edit_json(summary_path, chapters=listed)
            self._plant_stale_candidate("ch001")
            with self.subTest(case):
                self.assertEqual(self._compare()["mismatches"], [self._mismatch("ch001", ["not_in_summary"])])
                self.assertFalse((self.candidate / "ch001").exists())
        stored = json.loads(path.read_text(encoding="utf-8"))
        path.write_text("{", encoding="utf-8")  # it may have been replayable
        self.assertEqual(self._compare()["mismatches"], [self._mismatch("ch001", ["not_in_summary"])])
        path.write_text(json.dumps({**stored, "replayable": False}), encoding="utf-8")
        self.assertEqual(self._compare(expected=1)["mismatches"], [])

    def test_a_failed_comparison_leaves_no_earlier_verdict(self):
        self._compare()
        (self.data_root / "00_Config/novel_registry.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self._main()
        self.assertFalse((self.out / "candidate/summary.json").exists())

    def test_an_unusable_reference_chapter_is_a_mismatch(self):
        path = self.reference / "ch001/chapter.json"
        stored = json.loads(path.read_text(encoding="utf-8"))
        without_served = {key: value for key, value in stored.items() if key != "served"}
        cases = {
            "bad JSON": "{", "not an object": "[]", "missing key": json.dumps(without_served),
            "not replayable": json.dumps({**stored, "replayable": False}),
            "another chapter": json.dumps({**stored, "chapter_id": "ch009"}),
            "unusable inputs": json.dumps({**stored, "inputs": "--output=x"}), "no file": None,
        }
        for case, content in cases.items():
            with self.subTest(case):
                if content is None:
                    path.unlink()
                else:
                    path.write_text(content, encoding="utf-8")
                self._plant_stale_candidate("ch001")
                summary = self._compare()
                self.assertEqual(summary["mismatches"], [self._mismatch("ch001", ["reference_missing"])])
                self.assertFalse((self.candidate / "ch001").exists())
                self.assertEqual(summary["matched"], 1)

    def test_a_reference_entry_that_cannot_be_read_is_a_mismatch(self):
        entry = self.reference / "ch001"
        expected = [self._mismatch("ch001", ["harness_error"], error_type="PermissionError")]
        for path in (entry / "chapter.json", entry / "inputs" / self.fixture.novel_folder):
            mode = path.stat().st_mode
            path.chmod(0)
            self.addCleanup(path.chmod, mode)
            with self.subTest(path.name):
                self.assertEqual(self._compare()["mismatches"], expected)
            path.chmod(mode)

    def test_an_entry_left_aside_is_not_compared(self):
        aside = self.reference / ".replaced"
        shutil.copytree(self.reference / "ch001", aside / "ch001")
        self.assertEqual(self._compare()["mismatches"], [])

    def test_the_same_failure_on_both_sides_is_not_a_match(self):
        shutil.rmtree(self.run_dir / "trace")
        listed = (self.out / "reference/summary.json").read_text(encoding="utf-8")
        shutil.rmtree(self.reference)  # a good entry would be kept
        self._build()
        # As if the summary were older than the entries.
        (self.out / "reference/summary.json").write_text(listed, encoding="utf-8")
        mismatches = self._compare(expected=2)["mismatches"]  # the files hold none, the summary lists two
        self.assertEqual([item["keys"] for item in mismatches], [["reference_missing"]] * 2)

    def test_harness_failure_is_a_mismatch_and_the_other_chapter_is_compared(self):
        self._compare()  # leaves a result that must not survive the failure
        failures = (OSError("disk"), ValueError("bad"), subprocess.CalledProcessError(128, ["git"]))
        for step in ("restore_sandbox", "replay_chapter"):
            original = getattr(reference, step)
            for failure in failures:
                def fail_for_ch001(**kwargs):
                    if "ch001" in (kwargs.get("chapter_id"), kwargs.get("inputs_dir", self.tmp).parent.name):
                        raise failure
                    return original(**kwargs)

                with self.subTest(step=step, failure=failure), patch.object(reference, step, fail_for_ch001):
                    summary = self._compare()
                    self.assertEqual(summary["matched"], 1)
                    self.assertEqual(summary["mismatches"], [
                        self._mismatch("ch001", ["harness_error"], error_type=type(failure).__name__)])
                    self.assertFalse((self.candidate / "ch001").exists())

    def test_a_run_that_is_gone_is_a_mismatch(self):
        shutil.rmtree(self.run_dir)
        self._plant_stale_candidate()
        self.assertEqual(self._compare()["mismatches"], [
            self._mismatch(chapter_id, ["run_missing"]) for chapter_id in self.fixture.chapter_ids])
        self.assertEqual(list(self.candidate.iterdir()), [])
        self.assertIn("ch001: run_missing\n", self._main()[1])

    def test_a_linked_reference_chapter_is_refused_and_its_old_candidate_removed(self):
        moved = self.tmp / "moved"
        (self.reference / "ch001").rename(moved)
        (self.reference / "ch001").symlink_to(moved, target_is_directory=True)
        self._plant_stale_candidate("ch001")
        before = snapshot(moved)
        self.assertEqual(self._compare()["mismatches"],
                         [self._mismatch("ch001", ["harness_error"], error_type="ValueError")])
        self.assertFalse((self.candidate / "ch001").exists())
        self.assertEqual(snapshot(moved), before)

    def test_the_summary_names_the_engines(self):
        summary = self._compare()
        self.assertEqual((summary["engine"], summary["reference_engines"]), ("novel_engine", ["novel_pipeline"]))
        self._edit_json(self.reference / "ch002/chapter.json", engine="another_engine")
        self.assertEqual(self._compare()["reference_engines"], ["another_engine", "novel_pipeline"])
        self.assertIn("engine: novel_engine\nreference engines: another_engine, novel_pipeline\n", self._main()[1])

    def test_an_engine_is_not_compared_with_itself_unless_told_to(self):
        self.assertEqual(self._main()[0], 0)
        mark_built_by(self.out / "reference", "novel_engine")
        errors = io.StringIO()
        with redirect_stderr(errors), patch.object(reference, "replay_chapter") as replay:
            self.assertEqual(self._main(), (4, ""))
        replay.assert_not_called()
        self.assertRegex(errors.getvalue(), r"\Aerror: [^\n]*novel_engine[^\n]*--allow-same-engine[^\n]*\n\Z")
        self.assertFalse((self.out / "candidate/summary.json").exists())  # not the verdict asked for
        code, printed = self._main("--allow-same-engine")
        self.assertEqual(code, 0)
        self.assertIn("engine: novel_engine\nreference engines: novel_engine\n", printed)
        # A second engine in the reference set gives the comparison something to prove.
        self._edit_json(self.reference / "ch002/chapter.json", engine="another_engine")
        self.assertEqual(self._main()[0], 0)

    def test_compare_has_no_engine_option(self):
        errors = io.StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            self._main("--engine", "novel_engine")
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("unrecognized arguments: --engine novel_engine", errors.getvalue())

    def test_a_set_built_by_the_removed_engine_is_compared(self):
        shutil.rmtree(self.out / "reference")
        self.assertEqual({item["engine"] for item in self._build()["chapters"]}, {"novel_engine"})
        mark_built_by(self.out / "reference", "novel_pipeline")
        summary = self._compare()
        self.assertEqual((summary["engine"], summary["reference_engines"]), ("novel_engine", ["novel_pipeline"]))
        self.assertEqual((summary["matched"], summary["mismatches"]), (2, []))

    def test_a_lost_recording_is_a_mismatch(self):
        shutil.rmtree(self.run_dir / "trace")
        summary = self._compare()
        self.assertEqual(summary["matched"], 0)
        for mismatch in summary["mismatches"]:
            self.assertLessEqual({"replayable", "reason", "served"}, set(mismatch["keys"]))

    def test_the_candidate_replays_what_the_reference_took_from_a_commit(self):
        commit = self._commit(-1)
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")  # changes the prompts of ch001 only
        self._commit(1)
        mark_built_by(self.out / "reference", "novel_engine")  # or it could not be built again
        inputs = {item["chapter_id"]: item["inputs"] for item in self._build("auto", replace=True)["chapters"]}
        self.assertEqual(inputs, {"ch001": commit, "ch002": "worktree"})
        shutil.rmtree(self.data_root / ".git")
        self.assertEqual(self._compare(allow_same_engine=True)["mismatches"], [])
        for chapter_id, expected in inputs.items():
            stored = json.loads((self.candidate / chapter_id / "chapter.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["inputs"], expected)

    def test_compare_writes_only_the_candidate(self):
        (self.reference / "ch002/chapter.json").unlink()
        before = snapshot(self.out / "reference"), tree_digest(self.out / "reference")
        data_before = snapshot(self.data_root)
        self._compare()
        with self._changed_prompt():
            self._compare()
        self.assertEqual((snapshot(self.out / "reference"), tree_digest(self.out / "reference")), before)
        self.assertEqual(snapshot(self.data_root), data_before)

    def test_unsafe_ids_are_reported_and_not_followed(self):
        victim = self.tmp / "victim"
        victim.mkdir()
        (victim / "chapter.json").write_text("{}", encoding="utf-8")
        summary_path = self.out / "reference/summary.json"
        chapters = json.loads(summary_path.read_text(encoding="utf-8"))["chapters"]
        climbing = os.path.relpath(victim, self.reference)
        chapters[0]["chapter_id"] = climbing
        self._edit_json(summary_path, chapters=chapters)
        before = snapshot(self.tmp)
        summary = self._compare(expected=3)  # the listed two, and ch001, which is no longer listed
        self.assertEqual(summary["mismatches"], [
            self._mismatch(climbing, ["harness_error"], error_type="ValueError"),
            self._mismatch("ch001", ["not_in_summary"])])
        self.assertEqual({path.name for path in self.candidate.iterdir()}, {"ch002"})
        self.assertEqual({path: value for path, value in snapshot(self.tmp).items() if path in before}, before)

    def test_links_are_refused(self):
        outside = self.tmp / "outside"
        (outside / "ch001").mkdir(parents=True)
        (outside / "ch001/keep.txt").write_text("keep", encoding="utf-8")
        before = snapshot(outside), snapshot(self.out / "reference")
        self.candidate.parent.mkdir(parents=True)
        for target in (outside, self.reference):  # out of the output folder, and into the reference set
            with self.subTest(target=target.name):
                self.candidate.symlink_to(target, target_is_directory=True)
                self.assertEqual([item["keys"] for item in self._compare()["mismatches"]], [["harness_error"]] * 2)
                self.candidate.unlink()
        shutil.rmtree(self.out / "candidate")
        shutil.rmtree(self.out / "work")
        for name in ("candidate", "work"):
            with self.subTest(name):
                (self.out / name).symlink_to(outside, target_is_directory=True)
                with self.assertRaises(ValueError):
                    self._main()
                (self.out / name).unlink()
        (self.out / "candidate").mkdir()
        (self.out / "candidate/summary.json").symlink_to(self.out / "reference/summary.json")
        self._compare()
        self.assertEqual((snapshot(outside), snapshot(self.out / "reference")), before)

    def test_failed_sandbox_removal_is_not_hidden(self):
        with patch.object(os, "rmdir", side_effect=PermissionError), self.assertRaises(PermissionError):
            self._main()

    def test_cli_reports_mismatches_without_chapter_text(self):
        code, printed = self._main()
        self.assertEqual(code, 0)
        self.assertEqual(printed, "engine: novel_engine\nreference engines: novel_pipeline\n"
                                  "compared: 2\nmatched: 2\nmismatches: 0\n")
        self._edit_json(self.reference / "ch002/chapter.json", error="another message")
        with self._changed_output():
            code, printed = self._main()
        self.assertEqual(code, 4)
        ids = f"{self.fixture.novel_id} {self.fixture.run_id}"
        for expected in ("compared: 2", "matched: 0", "mismatches: 2", f"{ids} ch001: staged_sha256",
                         f"{ids} ch002: error"):
            self.assertIn(expected, printed)
        with patch.object(reference, "restore_sandbox", side_effect=OSError("meaning changed")):
            code, failed = self._main()
        self.assertEqual(code, 4)
        self.assertIn(f"{ids} ch001: harness_error (OSError)", failed)
        written = printed + failed + (self.out / "candidate/summary.json").read_text(encoding="utf-8")
        self.assertNotIn("meaning changed", written)
        self.assertNotIn("another message", written)
        for recorded in CHAPTERS.values():
            for text in (recorded["thai"], recorded["source"], recorded["qa"], recorded["thai_title"]):
                self.assertNotIn(text.split("\n")[0], written)


if __name__ == "__main__":
    unittest.main()
