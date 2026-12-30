"""Drive the new command line and the old one with the same arguments."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from novel_engine import cli
from novel_pipeline import cli as old_cli
from tests.support import ROOT


CONFIG = str(ROOT / "One Hit Kill Swordmaster/.system/config.yaml")
COMMANDS = ("run", "lean-run", "resume", "status", "preflight", "init-novel", "fetch", "translate-titles")


def call(module, main):
    """Return what one CLI did: exit code, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            patch.object(module, "configure_logging", autospec=True):  # leaves the root logger alone
        try:
            code = main()
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def call_new(argv):
    return call(cli, lambda: cli.main(argv))


def call_old(argv):
    with patch.object(sys, "argv", ["novel-pipeline", *argv]):
        return call(old_cli, old_cli.main)


def run_new(argv):
    """Return what call_new saw, plus the argument lists forwarded to the Lean run."""
    with patch("novel_engine.run.batch.main", autospec=True, return_value=0) as run:
        result = call_new(argv)
    return result, [item.args[0] for item in run.call_args_list]


def run_old(argv):
    with patch("novel_pipeline.lean.main", autospec=True, return_value=0) as run:
        result = call_old(argv)
    return result, [item.args[0] for item in run.call_args_list]


def subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    return next(action for action in parser._actions
                if isinstance(action, argparse._SubParsersAction)).choices


class CliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

        self.new_root, self.old_root = self.root / "new", self.root / "old"

    def use_temporary_workspaces(self, *, adapter: str = "") -> None:
        """Make each CLI load the real config with its workspace moved to a temporary folder of its own."""
        for module, root in ((cli, self.new_root), (old_cli, self.old_root)):
            root.mkdir()
            load = module.load_app_config

            def load_moved(path, load=load, root=root):
                config = load(path)
                config.workspace = type(config.workspace).from_root(root)
                config.source.adapter = adapter
                return config

            patcher = patch.object(module, "load_app_config", load_moved)
            patcher.start()
            self.addCleanup(patcher.stop)

    def assert_same_result(self, new, old) -> None:
        """Compare two results, which hold text at any depth, with each CLI's own workspace masked."""
        self.assertEqual(repr(new).replace(str(self.new_root), "<root>"),
                         repr(old).replace(str(self.old_root), "<root>"))

    def assert_same_source(self, chapter_id: str, text: str) -> None:
        new, old = (json.loads((root / "03_Raw" / chapter_id / "source.json").read_text(encoding="utf-8"))
                    for root in (self.new_root, self.old_root))
        self.assertEqual(new, old)
        self.assertIn(text, new["raw_text"])

    def test_commands_are_the_eight_kept_ones(self):
        self.assertEqual(set(subcommands(cli.build_parser())), set(COMMANDS))
        self.assertEqual(set(cli.COMMAND_HANDLERS), set(COMMANDS))

    def test_kept_commands_have_the_same_options_as_the_old_cli(self):
        new, old = subcommands(cli.build_parser()), subcommands(old_cli.build_parser())
        for command in COMMANDS:
            if command != "translate-titles":  # the old engine kept it as a script
                self.assertEqual(new[command].format_help(), old[command].format_help())

    def test_run_commands_forward_the_same_arguments_as_the_old_cli(self):
        cases = [
            (["--config", CONFIG, "--run-id", "r1", "run", "--range", "ch001-ch002"], True),
            (["--config", CONFIG, "run", "--run-id", "r1", "--chapter-id", "ch003"], True),
            (["--config", CONFIG, "run", "--run-id", "r1"], True),  # falls back to the novel id
            (["--config", CONFIG, "run", "--range", "ch001"], False),
            (["--config", CONFIG, "run", "--run-id", "r1", "--range", "ch001", "--force"], False),
            (["--config", CONFIG, "--force", "run", "--run-id", "r1", "--range", "ch001"], False),
            (["--config", CONFIG, "run", "--run-id", "r1", "--range", "ch001", "--style-profile", "x"], False),
            (["--config", CONFIG, "run", "--run-id", "r1", "--range", "ch001",
              "--stop-after", "glossary-scan", "--adapter", "piaotia"], False),
            (["--config", CONFIG, "run", "--run-id", "r1", "--text", "abc"], False),
            (["--config", CONFIG, "lean-run", "--chapters", "ch001", "--run-id", "r1", "--resume", "--dry-run"], True),
            (["--config", CONFIG, "lean-run", "--chapters", "ch001", "--run-id", "r1",
              "--trace-dir", "t", "--checkpoint-dir", "c"], True),
            (["--config", CONFIG, "--novel", "wrong-id", "status"], False),
            (["--config", str(self.root / "missing.yaml"), "status"], False),
            (["run"], False),  # no --config
        ]
        for argv, forwards in cases:
            with self.subTest(argv=argv):
                new = run_new(argv)
                self.assertEqual(new, run_old(argv))
                self.assertEqual((new[0][0], len(new[1])), (0, 1) if forwards else (1, 0))

    def test_a_failing_run_is_reported_like_the_old_cli(self):
        argv = ["--config", CONFIG, "run", "--run-id", "r1", "--range", "ch001"]
        with patch("novel_engine.run.batch.main", autospec=True, side_effect=RuntimeError("boom")):
            new = call_new(argv)
        with patch("novel_pipeline.lean.main", autospec=True, side_effect=RuntimeError("boom")):
            self.assertEqual(new, call_old(argv))
        self.assertEqual(new, (1, "", "[ERROR] Lean run failed: boom\n"))

    def test_status_and_resume_match_the_old_cli(self):
        self.use_temporary_workspaces()
        no_runs = run_new(["--config", CONFIG, "status"])
        self.assert_same_result(no_runs, run_old(["--config", CONFIG, "status"]))
        self.assertEqual(no_runs[0][0], 1)

        for run_id, report in (("r1", {"chapters_requested": "ch001-ch002", "note": "ตอน"}), ("empty", {})):
            for root in (self.new_root, self.old_root):
                run_root = root / "04_Work/_lean_runs" / run_id
                run_root.mkdir(parents=True)
                (run_root / "lean_run_report.json").write_text(json.dumps(report), encoding="utf-8")
        for argv, code in (
            (["status"], 0),
            (["--run-id", "r1", "status"], 0),
            (["--run-id", "missing", "status"], 1),
            (["--run-id", "r1", "resume"], 0),
            (["resume", "--run-id", "missing"], 1),
            (["resume", "--run-id", "empty"], 1),
            (["resume"], 1),
            (["--run-id", "r1", "resume", "--until-chapter", "ch001"], 1),
            (["--run-id", "r1", "resume", "--force", "--until-block", "ch001-block-001"], 1),
        ):
            with self.subTest(argv=argv):
                new = run_new(["--config", CONFIG, *argv])
                self.assert_same_result(new, run_old(["--config", CONFIG, *argv]))
                self.assertEqual(new[0][0], code)

    def test_preflight_prints_and_exits_like_the_old_cli(self):
        for blocking in ([], ["no key"]):
            summary = {"blocking_reasons": blocking, "note": "ตอน"}
            for argv in (["preflight"], ["preflight", "--json"]):
                results = []
                for module, run in ((cli, call_new), (old_cli, call_old)):
                    with patch.object(module, "build_preflight_summary", autospec=True, return_value=summary), \
                            patch.object(module, "print_preflight_summary", autospec=True, side_effect=print):
                        results.append(run(["--config", CONFIG, *argv]))
                self.assertEqual(results[0], results[1])
                self.assertEqual(results[0][0], 1 if blocking else 0)

    def test_init_novel_passes_and_prints_the_same_as_the_old_cli(self):
        argv = ["--config", CONFIG, "init-novel", "--project-root", str(self.root / "New"), "--title", "New",
                "--source-url", "https://example.com/toc", "--alias", "a", "--alias", "b", "--genre", "comedy"]
        paths = {"project_root": "p", "config_path": "c", "profile_path": "n"}
        for outcome, code in (({"return_value": paths}, 0),
                              ({"return_value": {**paths, "research_profile_path": "r"}}, 0),
                              ({"side_effect": ValueError("taken")}, 1)):
            results = []
            for module, run in ((cli, call_new), (old_cli, call_old)):
                with patch.object(module, "initialize_novel_project", autospec=True, **outcome) as setup:
                    printed = run(argv)
                arguments = dict(setup.call_args.kwargs)
                arguments["template_config"] = arguments["template_config"].novel_id
                results.append((printed, arguments))
            self.assertEqual(results[0], results[1])
            self.assertEqual(results[0][0][0], code)

    def test_fetch_from_a_file_matches_the_old_cli(self):
        self.use_temporary_workspaces()
        source = self.root / "chapter.txt"
        source.write_text("Chapter 1\n\nBody.", encoding="utf-8")
        for argv, code in ((["fetch"], 1), (["fetch", "--input-file", str(source)], 0),
                           (["fetch", "--input-file", str(source), "--chapter-id", "ch001"], 0)):
            new = call_new(["--config", CONFIG, *argv])
            self.assert_same_result(new, call_old(["--config", CONFIG, *argv]))
            self.assertEqual(new[0], code)
        self.assert_same_source("ch001", "Body.")

    def test_fetch_from_an_adapter_matches_the_old_cli(self):
        self.use_temporary_workspaces(adapter="configured")
        manifest = [{"index": number, "chapter_id": f"ch{number:03d}", "title": f"Chapter {number}",
                     "url": f"https://example.com/{number}"} for number in range(1, 13)]
        for root in (self.new_root, self.old_root):
            (root / "03_Raw").mkdir()
            (root / "03_Raw/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        sources = []

        def fake_adapter(source):
            sources.append((source.adapter, source.toc_url))
            return SimpleNamespace(fetch_chapter_text=lambda meta: f"{meta.title}\n\nBody.")

        with patch.object(cli, "get_adapter", fake_adapter), patch("novel_pipeline.adapters.get_adapter", fake_adapter):
            for argv in (["fetch"], ["fetch", "--adapter", "other", "--toc-url", "https://example.com/toc"],
                         ["fetch", "--chapter-id", "ch002"]):
                new = call_new(["--config", CONFIG, *argv])
                self.assert_same_result(new, call_old(["--config", CONFIG, *argv]))
                self.assertEqual(new[0], 0)
                self.assertEqual(sources[-2], sources[-1])
        self.assertEqual(sources[2], ("other", "https://example.com/toc"))
        self.assert_same_source("ch002", "Body.")

    def test_removed_commands_are_rejected_by_the_parser(self):
        for command in ("report", "inspect-block", "rerun-block", "scan-terms", "approve-terms",
                        "translate-literal", "refine", "qa", "format"):
            with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
                cli.main(["--config", CONFIG, command])
            self.assertEqual(caught.exception.code, 2)

    def test_non_lean_config_is_rejected(self):
        for raw_config in ({"pipeline_engine": "legacy"}, {}):
            config = SimpleNamespace(raw_config=raw_config, novel_id="fixture")
            with patch.object(cli, "load_app_config", autospec=True, return_value=config), patch.dict(
                cli.COMMAND_HANDLERS, {"run": lambda *args: self.fail("a non-Lean config must not run")}
            ):
                self.assertEqual(call_new(["--config", "fixture.yaml", "run"]),
                                 (1, "", "[ERROR] The workspace CLI supports Lean configs only.\n"))

    def test_translate_titles_passes_the_parsed_range(self):
        for argv, run_id in (
            (["translate-titles", "--range", "ch001-ch003", "--run-id", "t1"], "t1"),
            (["--run-id", "t1", "translate-titles", "--range", "ch001-ch003"], "t1"),
            (["translate-titles", "--range", "ch001-ch003"], ""),
        ):
            with patch.object(cli, "translate_chapter_titles", autospec=True) as tool:
                self.assertEqual(call_new(["--config", CONFIG, *argv]), (0, "", ""))
            self.assertEqual(tool.call_args.kwargs["config"].config_path, Path(CONFIG))
            self.assertEqual(tool.call_args.kwargs["chapter_ids"], ["ch001", "ch002", "ch003"])
            self.assertEqual(tool.call_args.kwargs["run_id"], run_id)

    def test_translate_titles_requires_a_range(self):
        self.assertEqual(call_new(["--config", CONFIG, "translate-titles"])[0], 2)

    def test_module_entry_point_runs(self):
        done = subprocess.run([sys.executable, "-m", "novel_engine", "--help"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        for command in COMMANDS:
            self.assertIn(command, done.stdout)


if __name__ == "__main__":
    unittest.main()
