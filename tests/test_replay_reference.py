from __future__ import annotations

from contextlib import redirect_stdout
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
from tests.replay_fixture import CHAPTERS, build_recorded_fixture, write_glossary_term
from tests.support import ROOT, snapshot


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()
        self.fixture = build_recorded_fixture(self.tmp / "data", load_engine("novel_pipeline"))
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
                outcome = replay_chapter(engine=load_engine("novel_pipeline"), sandbox=sandbox,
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
                    self.assertFalse((self.reference / "ch001").exists())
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
            summary = self._build()
        self.assertEqual([call.kwargs["chapter_ids"] for call in build.call_args_list], [["ch002"]])
        self.assertEqual(summary["unreplayable_by_reason"], {"harness_error:ValueError": 5})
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
        summary = self._build()
        self.assertEqual(summary["unreplayable_by_reason"], {"harness_error:ValueError": 2})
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
        with patch.object(reference, "replay_chapter", wraps=replay_chapter) as replay:
            summary = self._build("auto")
        self.assertEqual(replay.call_count, 2)
        self.assertEqual(summary["unreplayable_by_reason"], {"no_trace_records": 2})

    def test_run_date_forces_the_commit(self):
        commit = self._change_glossary_after_the_run()
        self.assertEqual({chapter["inputs"] for chapter in self._build("run-date")["chapters"]}, {commit})
        self._edit_report(started_at="")
        self.assertEqual(self._build("run-date")["unreplayable_by_reason"], {"harness_error:ValueError": 2})

    def test_unknown_tracked_at_is_refused(self):
        with self.assertRaises(ValueError):
            self._build("yesterday")

    def test_novels_limits_the_build(self):
        self.assertEqual(self._build(novels=["another-novel"])["chapters"], [])
        self.assertEqual(len(self._build(novels=[self.fixture.novel_id])["chapters"]), 2)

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

    def test_experiment_runs_are_not_discovered(self):
        self.assertEqual([run.run_id for run in self._discover()], [self.fixture.run_id])
        self._edit_report(mode="experiment")
        self.assertEqual(self._discover(), [])

    def test_discovery_reads_the_report_and_skips_unusable_ones(self):
        for name, content in (("bad-json", b"{"), ("bad-utf8", b"\xff"), ("not-an-object", b"[]")):
            (self.runs_dir / name).mkdir()
            (self.runs_dir / name / "lean_run_report.json").write_bytes(content)
        (run,) = self._discover()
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
