"""Check preflight and new-novel setup in the new engine; no test starts a process or opens a connection."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import yaml

from novel_engine import preflight as new_preflight
from novel_engine.config import load_app_config
from novel_engine.preflight import _source_readiness, build_preflight_summary
from novel_engine.project_setup import initialize_novel_project
from novel_pipeline import preflight as old_preflight
from novel_pipeline.config import load_app_config as old_load
from tests.support import CONFIGS, ROOT, tree_digest


GIT_ANSWERS = {
    "rev-parse --is-inside-work-tree": (True, "true"),
    "branch --show-current": (True, "demo"),
    "rev-parse --short HEAD": (True, "abc1234"),
    "remote get-url origin": (False, ""),
    "status --short": (True, " M notes.md\n M 07_Reports/preflight_report.md"),
}


def fake_git(workspace_root: Path, *args: str) -> tuple[bool, str]:
    return GIT_ANSWERS[" ".join(args)]


def _write_profile(root: Path, state: str | None) -> None:
    payload: dict = {"novel_id": "fixture", "source": {"adapter": ""}}
    if state is not None:
        payload["setup"] = {"source_state": state}
    (root / "NOVEL_PROFILE.yaml").write_text(yaml.safe_dump(payload), encoding="utf-8")


def _write_source(root: Path, chapter_id: str) -> None:
    directory = root / "03_Raw" / chapter_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "source.json").write_text("{}", encoding="utf-8")


class SourceStateReadinessTests(unittest.TestCase):
    def test_pending_without_source_is_consistent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_profile(root, "pending")
            warnings: list[str] = []
            result = _source_readiness(root, warnings)
            self.assertTrue(result["state_consistent"])
            self.assertEqual(result["imported_chapters"], 0)
            self.assertEqual(warnings, [])

    def test_pending_with_imported_source_is_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_profile(root, "pending")
            _write_source(root, "ch001")
            warnings: list[str] = []
            result = _source_readiness(root, warnings)
            self.assertFalse(result["state_consistent"])
            self.assertEqual(result["imported_chapters"], 1)
            self.assertEqual(len(warnings), 1)
            self.assertIn("declares setup.source_state: pending", warnings[0])

    def test_fetched_without_source_is_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_profile(root, "fetched")
            warnings: list[str] = []
            result = _source_readiness(root, warnings)
            self.assertFalse(result["state_consistent"])
            self.assertIn("no chapter source.json", warnings[0])

    def test_fetched_with_source_is_consistent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_profile(root, "validated")
            _write_source(root, "ch001")
            _write_source(root, "ch002")
            warnings: list[str] = []
            result = _source_readiness(root, warnings)
            self.assertTrue(result["state_consistent"])
            self.assertEqual(result["imported_chapters"], 2)
            self.assertEqual(warnings, [])

    def test_legacy_vault_without_state_is_not_checked(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_profile(root, None)
            _write_source(root, "ch001")
            warnings: list[str] = []
            result = _source_readiness(root, warnings)
            self.assertEqual(result["declared_state"], "unset")
            self.assertTrue(result["state_consistent"])
            self.assertEqual(warnings, [])

    def test_missing_profile_is_not_checked(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            warnings: list[str] = []
            result = _source_readiness(Path(temporary), warnings)
            self.assertEqual(result["declared_state"], "unset")
            self.assertEqual(warnings, [])


class PreflightTests(unittest.TestCase):
    def setUp(self):
        for module in (old_preflight, new_preflight):  # the real one starts git
            patcher = patch.object(module, "_git_capture", fake_git)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_preflight_blocks_missing_opencode_without_calling_a_model(self):
        config = load_app_config(ROOT / "Deep Sea Embers/.system/config.yaml")
        original_which = shutil.which
        with patch("shutil.which", side_effect=lambda value: None if value == "opencode" else original_which(value)):
            result = build_preflight_summary(config)
        self.assertTrue(any("OpenCode" in issue for issue in result["blocking_reasons"]), result)

    def test_preflight_finds_the_go_transport_without_calling_a_model(self):
        config = load_app_config(ROOT / "Deep Sea Embers/.system/config.yaml")
        original_which = shutil.which
        with patch("shutil.which", side_effect=lambda value: "opencode" if value == "opencode" else original_which(value)):
            result = build_preflight_summary(config)
        provider = next(item for item in result["providers"] if item["provider"] == "opencode_go")
        self.assertEqual(provider["status"], "ready")
        self.assertTrue(provider["found"])
        self.assertFalse(any("Provider executable" in reason or "OpenCode CLI" in reason for reason in result["blocking_reasons"]))

    def test_preflight_summary_matches_the_old_engine(self):
        for installed in (True, False):
            with patch("shutil.which", side_effect=lambda name: f"/fake/{name}" if installed or name == "git" else None):
                for relative in CONFIGS[:2]:
                    with self.subTest(novel=relative, installed=installed):
                        self.assertEqual(new_preflight.build_preflight_summary(load_app_config(ROOT / relative)),
                                         old_preflight.build_preflight_summary(old_load(ROOT / relative)))


class NewNovelSetupTests(unittest.TestCase):
    def test_new_novel_setup_selects_lean_without_inheriting_voice(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            template = load_app_config(ROOT / CONFIGS[0])
            result = initialize_novel_project(
                template_config=template, project_root=Path(temporary) / "New Novel",
                title="New Novel", source_url="https://example.com/toc", genre="comedy",
            )
            generated = yaml.safe_load(result["config_path"].read_text(encoding="utf-8"))
            self.assertEqual(generated["pipeline_engine"], "lean")
            voice = (result["config_path"].parent / "lean_voice.md").read_text(encoding="utf-8")
            self.assertIn("comedy", voice)
            self.assertNotIn("Duncan", voice)

    def test_new_novel_setup_never_inherits_template_fetch_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            template = load_app_config(ROOT / CONFIGS[0])
            self.assertTrue(template.source.adapter, "template novel must have an adapter for this check")
            result = initialize_novel_project(
                template_config=template, project_root=Path(temporary) / "Import Only",
                title="Import Only", source_url="https://example.com/toc",
            )
            generated = yaml.safe_load(result["config_path"].read_text(encoding="utf-8"))
            self.assertEqual(generated["source"]["adapter"], "")
            profile = yaml.safe_load(result["profile_path"].read_text(encoding="utf-8"))
            self.assertEqual(profile["setup"]["source_state"], "pending")

    def test_new_novel_setup_records_explicit_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            template = load_app_config(ROOT / CONFIGS[0])
            result = initialize_novel_project(
                template_config=template, project_root=Path(temporary) / "Explicit",
                title="Explicit", source_url="https://example.com/toc",
                adapter="wetriedtls",
            )
            generated = yaml.safe_load(result["config_path"].read_text(encoding="utf-8"))
            self.assertEqual(generated["source"]["adapter"], "wetriedtls")

    def test_new_novel_gets_the_engine_templates(self):
        templates = ROOT / "novel_engine/templates"
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "new"
            initialize_novel_project(
                template_config=load_app_config(ROOT / CONFIGS[0]), project_root=target,
                title="Demo", source_url="https://example.invalid/toc",
            )
            for folder in ("prompts", "00_Templates"):
                expected = tree_digest(templates / folder)
                self.assertTrue(expected)
                self.assertNotEqual(expected, tree_digest(ROOT / "Deep Sea Embers" / folder))
                self.assertEqual(tree_digest(target / folder), expected)


if __name__ == "__main__":
    unittest.main()
