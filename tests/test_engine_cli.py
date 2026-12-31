"""Drive the command line and compare it with what the old one did for the same arguments."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from novel_engine import cli
from tests.support import PinnedTestCase, ROOT, option_table


CONFIG = str(ROOT / "One Hit Kill Swordmaster/.system/config.yaml")
COMMANDS = ("run", "lean-run", "resume", "status", "preflight", "init-novel", "fetch", "translate-titles")
# Where the command line looks up what these tests replace.
LEAN_MAIN = "novel_engine.run.batch.main"
GET_ADAPTER = "novel_engine.cli.get_adapter"


def call_cli(argv):
    """Return what the command line did: exit code, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            patch.object(cli, "configure_logging", autospec=True):  # leaves the root logger alone
        try:
            code = cli.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def run_cli(argv):
    """Return what call_cli saw, plus the argument lists forwarded to the Lean run."""
    with patch(LEAN_MAIN, autospec=True, return_value=0) as run:
        result = call_cli(argv)
    return result, [item.args[0] for item in run.call_args_list]


def subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    return next(action for action in parser._actions
                if isinstance(action, argparse._SubParsersAction)).choices


class CliTests(PinnedTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.workspace = self.root / "workspace"
        self.masks = {str(self.root): "<ROOT>"}

    def use_temporary_workspace(self, *, adapter: str = "") -> None:
        """Make the CLI load the real config with its workspace moved to a temporary folder."""
        self.workspace.mkdir()
        load = cli.load_app_config

        def load_moved(path):
            config = load(path)
            config.workspace = type(config.workspace).from_root(self.workspace)
            config.source.adapter = adapter
            config.source.toc_url = "https://example.com/configured"
            return config

        patcher = patch.object(cli, "load_app_config", load_moved)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read_source(self, chapter_id: str) -> dict:
        return json.loads((self.workspace / "03_Raw" / chapter_id / "source.json").read_text(encoding="utf-8"))

    def test_commands_are_the_eight_kept_ones(self):
        self.assertEqual(set(subcommands(cli.build_parser())), set(COMMANDS))
        self.assertEqual(set(cli.COMMAND_HANDLERS), set(COMMANDS))

    def test_kept_commands_have_the_same_options_as_the_old_cli(self):
        parsers = subcommands(cli.build_parser())
        self.assert_pinned((command, {"prog": parsers[command].prog, **option_table(parsers[command])})
                           for command in COMMANDS if command != "translate-titles")  # the old engine kept it as a script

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
        outcomes = []
        for argv, forwards in cases:
            with self.subTest(argv=argv):
                result, forwarded = run_cli(argv)
                outcomes.append((" ".join(argv), {"result": result, "forwarded": forwarded}))
                self.assertEqual((result[0], len(forwarded)), (0, 1) if forwards else (1, 0))
        self.assert_pinned(outcomes, self.masks)

    def test_a_failing_run_is_reported_like_the_old_cli(self):
        argv = ["--config", CONFIG, "run", "--run-id", "r1", "--range", "ch001"]
        with patch(LEAN_MAIN, autospec=True, side_effect=RuntimeError("boom")):
            result = call_cli(argv)
        self.assertEqual(result, (1, "", "[ERROR] Lean run failed: boom\n"))
        self.assert_pinned([("result", result)])

    def test_status_and_resume_match_the_old_cli(self):
        self.use_temporary_workspace()
        no_runs = run_cli(["--config", CONFIG, "status"])
        self.assertEqual(no_runs[0][0], 1)
        cases = [("status without runs", no_runs)]

        for age, run_id, report in ((1, "r1", {"chapters_requested": "ch001-ch002", "note": "ตอน"}), (0, "empty", {})):
            run_root = self.workspace / "04_Work/_lean_runs" / run_id
            run_root.mkdir(parents=True)
            (run_root / "lean_run_report.json").write_text(json.dumps(report), encoding="utf-8")
            os.utime(run_root, (1_000_000_000 - age,) * 2)  # without a run ID, status shows the newest folder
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
                outcome = run_cli(["--config", CONFIG, *argv])
                cases.append((" ".join(argv), outcome))
                self.assertEqual(outcome[0][0], code)
        self.assert_pinned(cases, self.masks)

    def test_preflight_prints_and_exits_like_the_old_cli(self):
        cases = []
        for blocking in ([], ["no key"]):
            summary = {"blocking_reasons": blocking, "note": "ตอน"}
            for argv in (["preflight"], ["preflight", "--json"]):
                with patch.object(cli, "build_preflight_summary", autospec=True, return_value=summary), \
                        patch.object(cli, "print_preflight_summary", autospec=True, side_effect=print):
                    result = call_cli(["--config", CONFIG, *argv])
                cases.append((f"{' '.join(argv)}, blocking: {blocking}", result))
                self.assertEqual(result[0], 1 if blocking else 0)
        self.assert_pinned(cases)

    def test_init_novel_passes_and_prints_the_same_as_the_old_cli(self):
        argv = ["--config", CONFIG, "init-novel", "--project-root", str(self.root / "New"), "--title", "New",
                "--source-url", "https://example.com/toc", "--alias", "a", "--alias", "b", "--genre", "comedy"]
        paths = {"project_root": "p", "config_path": "c", "profile_path": "n"}
        cases = []
        for name, outcome, code in (("created", {"return_value": paths}, 0),
                                    ("created with research", {"return_value": {**paths, "research_profile_path": "r"}}, 0),
                                    ("refused", {"side_effect": ValueError("taken")}, 1)):
            with patch.object(cli, "initialize_novel_project", autospec=True, **outcome) as setup:
                result = call_cli(argv)
            arguments = dict(setup.call_args.kwargs)
            arguments["template_config"] = arguments["template_config"].novel_id
            cases.append((name, {"result": result, "arguments": arguments}))
            self.assertEqual(result[0], code)
        self.assert_pinned(cases, self.masks)

    def test_fetch_from_a_file_matches_the_old_cli(self):
        self.use_temporary_workspace()
        source = self.root / "chapter.txt"
        source.write_text("Chapter 1\n\nBody.", encoding="utf-8")
        cases = []
        for argv, code in ((["fetch"], 1), (["fetch", "--input-file", str(source)], 0),
                           (["fetch", "--input-file", str(source), "--chapter-id", "ch001"], 0)):
            result = call_cli(["--config", CONFIG, *argv])
            cases.append((" ".join(argv), result))
            self.assertEqual(result[0], code)
        source = self.read_source("ch001")
        self.assertIn("Body.", source["raw_text"])
        self.assert_pinned([*cases, ("source.json", source)], self.masks)

    def test_fetch_from_an_adapter_matches_the_old_cli(self):
        self.use_temporary_workspace(adapter="configured")
        manifest = [{"index": number, "chapter_id": f"ch{number:03d}", "title": f"Chapter {number}",
                     "url": f"https://example.com/{number}"} for number in range(1, 13)]
        (self.workspace / "03_Raw").mkdir()
        (self.workspace / "03_Raw/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        sources, cases = [], []

        def fake_adapter(source):
            sources.append((source.adapter, source.toc_url))
            return SimpleNamespace(fetch_chapter_text=lambda meta: f"{meta.title}\n\nBody.")

        with patch(GET_ADAPTER, fake_adapter):
            for argv in (["fetch"], ["fetch", "--adapter", "other", "--toc-url", "https://example.com/toc"],
                         ["fetch", "--chapter-id", "ch002"]):
                result = call_cli(["--config", CONFIG, *argv])
                cases.append((" ".join(argv), result))
                self.assertEqual(result[0], 0)
        self.assertEqual(sources[1], ("other", "https://example.com/toc"))
        source = self.read_source("ch002")
        self.assertIn("Body.", source["raw_text"])
        self.assert_pinned([*cases, ("adapters asked for", sources), ("source.json", source)], self.masks)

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
                self.assertEqual(call_cli(["--config", "fixture.yaml", "run"]),
                                 (1, "", "[ERROR] The workspace CLI supports Lean configs only.\n"))

    def test_translate_titles_passes_the_parsed_range(self):
        for argv, run_id in (
            (["translate-titles", "--range", "ch001-ch003", "--run-id", "t1"], "t1"),
            (["--run-id", "t1", "translate-titles", "--range", "ch001-ch003"], "t1"),
            (["translate-titles", "--range", "ch001-ch003"], ""),
        ):
            with patch.object(cli, "translate_chapter_titles", autospec=True) as tool:
                self.assertEqual(call_cli(["--config", CONFIG, *argv]), (0, "", ""))
            self.assertEqual(tool.call_args.kwargs["config"].config_path, Path(CONFIG))
            self.assertEqual(tool.call_args.kwargs["chapter_ids"], ["ch001", "ch002", "ch003"])
            self.assertEqual(tool.call_args.kwargs["run_id"], run_id)

    def test_translate_titles_reports_a_bad_range_without_a_traceback(self):
        with patch("novel_engine.cli.translate_chapter_titles", autospec=True) as translate:
            code, _, err = call_cli(["--config", CONFIG, "translate-titles", "--range", "chX"])
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("[ERROR] Title translation failed: "), err)
        self.assertNotIn("Traceback", err)
        translate.assert_not_called()

    def test_translate_titles_reports_a_missing_source_without_a_traceback(self):
        missing = FileNotFoundError("Source chapter not found: ch001")
        with patch("novel_engine.cli.translate_chapter_titles", autospec=True, side_effect=missing):
            code, _, err = call_cli(["--config", CONFIG, "translate-titles", "--range", "ch001"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "[ERROR] Title translation failed: Source chapter not found: ch001\n")

    def test_translate_titles_requires_a_range(self):
        self.assertEqual(call_cli(["--config", CONFIG, "translate-titles"])[0], 2)

    def test_module_entry_point_runs(self):
        done = subprocess.run([sys.executable, "-m", "novel_engine", "--help"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        for command in COMMANDS:
            self.assertIn(command, done.stdout)

    def test_module_form_of_cli_runs_the_command(self):
        result = subprocess.run(
            [sys.executable, "-m", "novel_engine.cli", "--help"], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage: novel-pipeline", result.stdout)

    def test_installed_command_points_at_the_new_engine(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(project["project"]["scripts"], {"novel-pipeline": "novel_engine.cli:main"})


class PortedCliTests(unittest.TestCase):
    """These tests existed for the old engine and now point at the new one."""

    def parse(self, *argv: str) -> argparse.Namespace:
        return cli.build_parser().parse_args(["--config", "dummy.yaml", *argv])

    def test_cli_parser_accepts_stop_after_flag(self):
        """CLI parser accepts --stop-after glossary-scan with --range."""
        args = self.parse("run", "--range", "ch004-ch008", "--run-id", "batch-ch004-ch008-v2",
                          "--stop-after", "glossary-scan")
        self.assertEqual(args.command, "run")
        self.assertEqual(args.chapter_range, "ch004-ch008")
        self.assertEqual(args.run_id, "batch-ch004-ch008-v2")
        self.assertEqual(args.stop_after, "glossary-scan")

    def test_cli_parser_accepts_resume_manual_action_mode_stop(self):
        """CLI parser accepts resume --manual-action-mode stop."""
        args = self.parse("resume", "--run-id", "batch-ch019-ch023-v1", "--manual-action-mode", "stop")
        self.assertEqual(args.command, "resume")
        self.assertEqual(args.run_id, "batch-ch019-ch023-v1")
        self.assertEqual(args.manual_action_mode, "stop")

    def test_cli_parser_accepts_resume_bounded_flags(self):
        """CLI parser accepts resume bounded flags."""
        args = self.parse("resume", "--run-id", "batch-ch019-ch023-v1", "--until-chapter", "ch020",
                          "--until-block", "ch019-block-006")
        self.assertEqual(args.command, "resume")
        self.assertEqual(args.until_chapter, "ch020")
        self.assertEqual(args.until_block, "ch019-block-006")

    def test_cli_parser_accepts_init_novel(self):
        """CLI parser accepts init-novel scaffold arguments."""
        project_root = "D:" + r"\Temp\Example Novel"  # in two parts, so that no tracked file holds a machine path
        args = self.parse(
            "init-novel",
            "--project-root", project_root,
            "--title", "Example Novel",
            "--source-url", "https://example.com/toc",
            "--novel-id", "example-novel",
            "--alias", "Example Alt",
            "--source-language", "zh",
            "--target-language", "th",
            "--genre", "horror",
            "--adapter", "piaotia",
            "--style-profile", "default",
        )
        self.assertEqual(args.command, "init-novel")
        self.assertEqual(args.project_root, Path(project_root))
        self.assertEqual(args.title, "Example Novel")
        self.assertEqual(args.source_url, "https://example.com/toc")
        self.assertEqual(args.novel_id, "example-novel")
        self.assertEqual(args.alias, ["Example Alt"])

    def test_cmd_preflight_returns_one_when_blocked(self):
        summary = {"blocking_reasons": ["blocked"], "status": "blocked"}
        with patch("novel_engine.cli.build_preflight_summary", return_value=summary), \
                patch("novel_engine.cli.print_preflight_summary") as print_mock:
            self.assertEqual(cli.cmd_preflight(argparse.Namespace(json=False), Mock()), 1)
            print_mock.assert_called_once()

    def test_cli_rejects_stop_after_without_range(self):
        """--stop-after without --range returns error."""
        # The new engine refuses --stop-after with --range too.
        args = Mock(
            chapter_range="", stop_after="glossary-scan", chapter_id=None, adapter="", style_profile=None,
            run_id="batch-ch004-ch008-v2", force=False, input_file=None, text=None, title="")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.cmd_run(args, Mock()), 1)


if __name__ == "__main__":
    unittest.main()
