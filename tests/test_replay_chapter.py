from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from novel_engine import config as engine_config
from novel_engine.replay.chapter_replay import replay_chapter
from novel_engine.replay.engines import load_engine
from novel_engine.replay.fake_provider import ReplayProvider
from novel_engine.replay.sandbox import build_sandbox, commit_before
from novel_engine.run import batch
from tests.replay_fixture import NOVEL_FOLDER, build_recorded_fixture, write_glossary_term
from tests.support import CONFIGS, PinnedTestCase, ROOT, routed_models, setting_masks, snapshot


class TemporaryDirectoryTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)


class SnapshotTests(TemporaryDirectoryTestCase):
    def test_snapshot_notices_an_empty_directory(self):
        before = snapshot(self.tmp, skip=self.tmp / "work/out")
        (self.tmp / "work/out").mkdir(parents=True)  # holds nothing but what is skipped
        (self.tmp / "file").write_text("x", encoding="utf-8")
        self.assertEqual(before, {"./": (0, 0)})
        self.assertEqual(list(snapshot(self.tmp, skip=self.tmp / "work/out")), ["file"])
        (self.tmp / "stray").mkdir()
        self.assertEqual(set(snapshot(self.tmp, skip=self.tmp / "work/out")), {"file", "stray/"})


class LoadEngineTests(unittest.TestCase):
    def test_the_removed_engine_is_named_in_the_error(self):
        with self.assertRaises(ValueError) as caught:
            load_engine("novel_pipeline")
        self.assertEqual(str(caught.exception), "The old engine novel_pipeline was removed; "
                                                "entries it built can still be compared, not rebuilt.")
        with self.assertRaisesRegex(ValueError, r"\AUnknown engine: other\Z"):
            load_engine("other")


class ChapterReplayTests(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.engine = load_engine("novel_engine")
        self.fixture = build_recorded_fixture(self.tmp / "data", self.engine)
        self.novel_root = self.fixture.data_root / self.fixture.novel_folder
        self.run_dir = self.novel_root / "04_Work/_lean_runs" / self.fixture.run_id

    def _sandbox(self, chapter_id, name="a"):
        return build_sandbox(data_root=self.fixture.data_root, code_root=ROOT,
                             novel_folder=self.fixture.novel_folder, chapter_ids=[chapter_id],
                             dest=self.tmp / name / "ws")

    def _replay(self, chapter_id, name="a", *, sandbox=None, trace_dir=None, run_id=None):
        return replay_chapter(engine=self.engine, sandbox=sandbox or self._sandbox(chapter_id, name),
                              trace_dir=trace_dir or self.run_dir / "trace", run_id=run_id or self.fixture.run_id,
                              chapter_id=chapter_id, novel_id=self.fixture.novel_id, out_dir=self.tmp / name / "out")

    def test_replay_reproduces_the_recorded_run(self):
        outcome = self._replay("ch001")
        self.assertTrue(outcome.replayable, outcome.reason)
        self.assertEqual((outcome.status, outcome.error), ("promoted", ""))
        self.assertEqual(outcome.unused_records, 0)
        recorded = (self.run_dir / "_staged_output/ch001/ch001.md").read_bytes()
        self.assertEqual((self.tmp / "a/out/staged.md").read_bytes(), recorded)
        self.assertEqual([item["stage"] for item in outcome.served],
                         ["literal_translation", "refinement", "qa_judge", "term_harvest"])
        for item in outcome.served:
            self.assertEqual(set(item), {"stage", "prompt_sha256", "provider", "model", "system_prompt_sha256"})
            self.assertTrue(all(item.values()), item)

    def test_quality_failure_replays_as_quarantined(self):
        outcome = self._replay("ch002")
        self.assertTrue(outcome.replayable, outcome.reason)
        self.assertEqual(outcome.status, "quarantined")
        self.assertEqual(outcome.staged_sha256, "")
        self.assertFalse((self.tmp / "a/out/staged.md").exists())

    def test_two_replays_are_identical(self):
        self.assertEqual(self._replay("ch001", "a").to_dict(), self._replay("ch001", "b").to_dict())

    def test_changed_glossary_is_unreplayable_not_a_crash(self):
        write_glossary_term(self.novel_root / "01_Glossary", "lantern", "โคมไฟ")
        outcome = self._replay("ch001")
        self.assertFalse(outcome.replayable)
        self.assertEqual(outcome.reason, "prompt_mismatch:literal_translation#0")

    def test_missing_records_are_unreplayable(self):
        (self.tmp / "empty").mkdir()
        for name, reason in (("empty", "no_trace_records"), ("absent", "no_trace_folder")):
            with self.subTest(trace_dir=name):
                outcome = self._replay("ch001", name + "-run", trace_dir=self.tmp / name)
                self.assertEqual((outcome.replayable, outcome.reason), (False, reason))

    def test_engine_crash_is_unreplayable_not_a_crash(self):
        sandbox = self._sandbox("ch001")
        sandbox.config_path.unlink()
        outcome = self._replay("ch001", sandbox=sandbox)
        self.assertEqual((outcome.replayable, outcome.reason), (False, "engine_error:ConfigError"))
        self.assertIn("<WS>", outcome.error)
        self.assertNotIn(str(self.tmp), outcome.error)

    def test_answer_rejected_as_truncated_is_rejected_again(self):
        self.fixture = build_recorded_fixture(self.tmp / "truncated", self.engine, truncated_stage="refinement")
        self.novel_root = self.fixture.data_root / self.fixture.novel_folder
        self.run_dir = self.novel_root / "04_Work/_lean_runs" / self.fixture.run_id
        outcome = self._replay("ch001")
        self.assertTrue(outcome.replayable, outcome.reason)
        self.assertEqual((outcome.status, outcome.unused_records), ("promoted", 0))
        self.assertEqual([item["stage"] for item in outcome.served],
                         ["literal_translation", "refinement", "refinement", "qa_judge", "term_harvest"])
        self.assertEqual((self.tmp / "a/out/staged.md").read_bytes(),
                         (self.run_dir / "_staged_output/ch001/ch001.md").read_bytes())

    def test_sentinel_crash_is_reported_as_a_blocked_engine(self):
        with patch.object(batch, "run_production_sentinel", side_effect=RuntimeError("no Sentinel")):
            outcome = self._replay("ch001")
        self.assertEqual((outcome.replayable, outcome.reason), (False, "engine_blocked:ProductionGateError"))
        self.assertEqual((outcome.status, outcome.error), ("blocked", "ProductionGateError: no Sentinel"))

    def test_real_provider_call_is_refused(self):
        def call_provider(_provider, *, stage, prompt):
            self.engine.providers_module._run_provider_process(
                command=["true"], cwd=None, env={}, stdin_input=None, timeout=1)

        def start_process(_provider, *, stage, prompt):
            subprocess.run(["true"])

        def connect(_provider, *, stage, prompt):
            with socket.socket() as connection:
                connection.connect(("127.0.0.1", 9))

        def connect_ex(_provider, *, stage, prompt):
            with socket.socket() as connection:
                connection.connect_ex(("127.0.0.1", 9))

        def send_datagram(_provider, *, stage, prompt):
            with socket.socket(type=socket.SOCK_DGRAM) as connection:
                connection.sendto(b"", ("127.0.0.1", 9))

        def resolve_name(_provider, *, stage, prompt):
            socket.getaddrinfo("localhost", 9)

        def send_message(_provider, *, stage, prompt):
            with socket.socket(type=socket.SOCK_DGRAM) as connection:
                connection.sendmsg([b""], [], 0, ("127.0.0.1", 9))

        def run_in_shell(_provider, *, stage, prompt):
            os.system("true")

        def spawn(_provider, *, stage, prompt):
            os.waitpid(os.posix_spawn("/usr/bin/true", ["true"], {}), 0)

        def spawn_from_path(_provider, *, stage, prompt):
            os.waitpid(os.posix_spawnp("true", ["true"], {}), 0)

        for answer in (call_provider, start_process, connect, connect_ex, send_datagram, resolve_name,
                       send_message, run_in_shell, spawn, spawn_from_path):
            name = answer.__name__
            with self.subTest(name), patch.object(ReplayProvider, "answer", answer):
                outcome = self._replay("ch001", name)
                self.assertFalse(outcome.replayable)
                self.assertEqual(outcome.reason, "real_call_attempted")

    def test_unsafe_names_are_refused_before_anything_is_deleted(self):
        runs = self.novel_root / "04_Work/_lean_runs"
        for suffix in ("ch001", "ch002"):
            (runs / f"old--{suffix}").mkdir()
        before = snapshot(self.tmp)
        sandbox = self._sandbox("ch001")
        climbing = os.path.relpath(runs / "old", sandbox.novel_root / "04_Work/_lean_runs")
        for run_id, chapter_id in ((str(runs / "old"), "ch001"), (climbing, "ch001"), ("..", "ch001"),
                                   ("x", f"/../{climbing}--ch002")):
            with self.subTest(run_id=run_id, chapter_id=chapter_id), self.assertRaises(ValueError):
                self._replay(chapter_id, sandbox=sandbox, run_id=run_id)
        self.assertTrue((runs / "old--ch001").is_dir())
        self.assertTrue((runs / "old--ch002").is_dir())
        self.assertEqual({path: value for path, value in snapshot(self.tmp).items() if path in before}, before)

    def test_checkpoint_link_out_of_the_sandbox_is_refused(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        sandbox = self._sandbox("ch001")
        runs = sandbox.novel_root / "04_Work/_lean_runs"
        runs.mkdir()
        (runs / f"{self.fixture.run_id}--ch001").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self._replay("ch001", sandbox=sandbox)
        self.assertTrue(outside.is_dir())

    def test_failed_cleanup_is_not_hidden(self):
        sandbox = self._sandbox("ch001")
        self._replay("ch001", sandbox=sandbox)
        with patch.object(os, "rmdir", side_effect=PermissionError), self.assertRaises(PermissionError):
            self._replay("ch001", sandbox=sandbox)

    def test_replaying_into_the_same_folder_leaves_no_leftovers(self):
        sandbox, out_dir = self._sandbox("ch001"), self.tmp / "a/out"
        self._replay("ch001", sandbox=sandbox)
        self.assertEqual({path.name for path in out_dir.iterdir()}, {"chapter.json", "staged.md", "engine.log"})
        outcome = self._replay("ch001", sandbox=sandbox, trace_dir=self.tmp / "absent")
        self.assertEqual(outcome.reason, "no_trace_folder")
        self.assertEqual({path.name for path in out_dir.iterdir()}, {"chapter.json"})

    def test_replay_restores_everything_it_replaces(self):
        def state():
            return (dict(os.environ), self.engine.runner_cls.run, self.engine.providers_module._run_provider_process,
                    subprocess.Popen.__init__, socket.socket.connect, socket.socket.connect_ex,
                    socket.socket.sendto, socket.socket.sendmsg, socket.getaddrinfo, time.sleep,
                    os.system, os.posix_spawn, os.posix_spawnp,
                    getattr(self.engine.shared_root_owner, self.engine.shared_root_attr))
        before = state()
        self._replay("ch001")
        self.assertEqual(state(), before)

    def test_replay_leaves_the_data_root_untouched(self):
        before = snapshot(self.fixture.data_root)
        self._replay("ch001")
        self._replay("ch002", "b")
        self.assertEqual(snapshot(self.fixture.data_root), before)

    def test_error_text_hides_the_sandbox_path(self):
        sandbox = self._sandbox("ch001")
        shutil.rmtree(sandbox.novel_root / "03_Raw/ch001")
        outcome = self._replay("ch001", sandbox=sandbox)
        self.assertEqual((outcome.replayable, outcome.reason), (False, "engine_blocked:ValueError"))
        self.assertEqual(outcome.status, "blocked")
        self.assertIn("<WS>", outcome.error)
        self.assertNotIn(str(self.tmp), outcome.error)


class NewEngineReplayTests(TemporaryDirectoryTestCase, PinnedTestCase):
    def _trace_dir(self, fixture):
        return fixture.data_root / fixture.novel_folder / "04_Work/_lean_runs" / fixture.run_id / "trace"

    def _recorded_prompts(self, fixture):
        """Return every prompt of the recorded run by its hash."""
        requests = [json.loads(path.read_text(encoding="utf-8"))["request"]
                    for path in self._trace_dir(fixture).rglob("*.json")]
        return {request["user_prompt_sha256"]: request["user_prompt"] for request in requests}

    def _replay(self, engine, fixture, chapter_id, name):
        dest = self.tmp / name / chapter_id
        sandbox = build_sandbox(data_root=fixture.data_root, code_root=ROOT, novel_folder=fixture.novel_folder,
                                chapter_ids=[chapter_id], dest=dest / "ws")
        return replay_chapter(engine=engine, sandbox=sandbox, trace_dir=self._trace_dir(fixture),
                              run_id=fixture.run_id, chapter_id=chapter_id, novel_id=fixture.novel_id,
                              out_dir=dest / "out").to_dict()

    def test_new_engine_matches_the_old_engine_on_the_synthetic_run(self):
        engine = load_engine("novel_engine")
        config = engine_config.load_app_config(ROOT / NOVEL_FOLDER / ".system/config.yaml")
        cases = []
        for name, truncated_stage in (("plain", None), ("retried", "refinement")):
            fixture = build_recorded_fixture(self.tmp / name / "data", engine, truncated_stage=truncated_stage)
            prompts = self._recorded_prompts(fixture)
            statuses = {}
            for chapter_id in fixture.chapter_ids:
                outcome = self._replay(engine, fixture, chapter_id, name)
                self.assertTrue(outcome["replayable"], outcome["reason"])
                self.assertTrue(outcome["served"])
                self.assertEqual(outcome["unused_records"], 0)
                self.assertEqual(bool(outcome["staged_sha256"]), outcome["status"] == "promoted")
                statuses[chapter_id] = outcome["status"]
                asked = Counter()
                for item in outcome["served"]:
                    # The novel's settings decide the model. Its voice is in the refinement prompt, so that prompt
                    # is pinned as text with the voice masked, not as a hash.
                    stage = item["stage"]
                    routes = routed_models(config, {"term_harvest": "term_extraction"}.get(stage, stage))
                    self.assertEqual(item.pop("model"), routes[asked[stage]])
                    asked[stage] += 1
                    if stage == "refinement":
                        item["prompt"] = prompts[item.pop("prompt_sha256")]
                cases.append((f"{name} {chapter_id}", {key: outcome[key] for key in (
                    "replayable", "reason", "status", "error", "sentinel_counts", "served", "staged_sha256",
                    "unused_records")}))
            self.assertEqual(statuses, {"ch001": "promoted", "ch002": "quarantined"})
        self.assert_pinned(cases, setting_masks(config))


class SandboxTests(TemporaryDirectoryTestCase):
    def setUp(self):
        super().setUp()
        self.data_root = self.tmp / "data"
        self.glossary = self.data_root / "Novel/01_Glossary"
        self.glossary.mkdir(parents=True)
        self._git("init", "--quiet")
        write_glossary_term(self.glossary, "lantern", "โคมไฟ")
        self.commit_a = self._commit("2026-01-01T00:00:00+00:00")
        write_glossary_term(self.glossary, "bridge", "สะพาน")
        self.commit_b = self._commit("2026-01-02T00:00:00+00:00")

    def _git(self, *args, **environment):
        identity = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        completed = subprocess.run(["git", "-C", str(self.data_root), "-c", "commit.gpgsign=false", *args],
                                   env={**os.environ, **identity, **environment},
                                   check=True, capture_output=True, text=True)
        return completed.stdout.strip()

    def _commit(self, at):
        self._git("add", "-A")
        self._git("commit", "--quiet", "-m", "fixture", GIT_AUTHOR_DATE=at, GIT_COMMITTER_DATE=at)
        return self._git("rev-parse", "HEAD")

    def _build(self, name, tracked_at=None):
        return build_sandbox(data_root=self.data_root, code_root=ROOT, novel_folder="Novel",
                             chapter_ids=["ch001"], dest=self.tmp / name, tracked_at=tracked_at)

    def test_tracked_at_restores_tracked_files_from_that_commit(self):
        sandbox = self._build("old", self.commit_a)
        self.assertEqual(sandbox.inputs, self.commit_a)
        self.assertEqual([path.name for path in (sandbox.novel_root / "01_Glossary").rglob("*.md")], ["lantern.md"])

    def test_every_registered_novel_loads_inside_a_sandbox(self):
        for relative_config in CONFIGS:
            novel_folder = relative_config.split("/")[0]
            with self.subTest(novel_folder):
                sandbox = build_sandbox(data_root=ROOT, code_root=ROOT, novel_folder=novel_folder, chapter_ids=[],
                                        dest=self.tmp / "novels" / novel_folder)
                config = engine_config.load_app_config(sandbox.config_path)
                self.assertEqual(config.workspace.root, sandbox.novel_root)

    def test_untracked_files_and_the_present_state_come_from_disk(self):
        (self.glossary / "local.md").write_text("untracked", encoding="utf-8")
        old = self._build("old", self.commit_a)
        self.assertEqual({path.name for path in (old.novel_root / "01_Glossary").iterdir()}, {"lantern.md", "local.md"})
        current = self._build("current")
        self.assertEqual(current.inputs, "worktree")
        self.assertEqual({path.name for path in (current.novel_root / "01_Glossary").iterdir()},
                         {"lantern.md", "bridge.md", "local.md"})

    def test_commit_before_returns_the_last_commit_at_or_before_the_time(self):
        self.assertIsNone(commit_before(self.data_root, "2025-12-31T23:59:59.999999+00:00"))
        self.assertEqual(commit_before(self.data_root, "2026-01-01T00:00:00+00:00"), self.commit_a)
        self.assertEqual(commit_before(self.data_root, "2026-01-01T23:59:59.123456+00:00"), self.commit_a)
        self.assertEqual(commit_before(self.data_root, "2026-01-02T00:00:00.500000+00:00"), self.commit_b)
        self.assertEqual(commit_before(self.data_root, "2026-01-02T06:59:59+07:00"), self.commit_a)


if __name__ == "__main__":
    unittest.main()
