"""Check preflight and new-novel setup in the new engine; no test starts a process or opens a connection."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import yaml

from novel_engine import preflight as new_preflight
from novel_engine import project_setup
from novel_engine.config import load_app_config
from novel_engine.preflight import _source_readiness, build_preflight_summary
from novel_engine.project_setup import initialize_novel_project
from novel_engine.types import (
    AppConfig, BatchDefaults, ChunkingPolicy, ProviderSpec, ResearchProfile, SourceConfig, StageRouting, StyleProfile,
    WorkspacePaths,
)
from tests.support import CONFIGS, ROOT, PinnedTestCase, tree_digest


GIT_ANSWERS = {
    "rev-parse --is-inside-work-tree": (True, "true"),
    "branch --show-current": (True, "demo"),
    "rev-parse --short HEAD": (True, "abc1234"),
    "remote get-url origin": (False, ""),
    "status --short": (True, " M notes.md\n M 07_Reports/preflight_report.md"),
}


def fake_git(workspace_root: Path, *args: str) -> tuple[bool, str]:
    return GIT_ANSWERS[" ".join(args)]


def preflight_config(root: Path, *, executable: str, research: dict) -> AppConfig:
    """Return a one-provider config for a workspace that has every required folder."""
    for name in (".system", "01_Glossary", "03_Raw", "04_Work", "05_Output", "06_Logs", "07_Reports"):
        (root / name).mkdir()
    return AppConfig(
        config_path=root / ".system" / "config.yaml",
        workspace=WorkspacePaths.from_root(root),
        novel_id="test-novel",
        vault_root=root,
        source_language="zh",
        default_style_profile="default",
        batch=BatchDefaults(),
        chunking=ChunkingPolicy(),
        research_profile=ResearchProfile.from_mapping({
            "title": "Test Novel",
            "source_url": "https://example.com/toc",
            "synopsis": "Synopsis",
            "tags": ["mystery"],
            "style_notes": "Keep the tone restrained.",
            **research,
        }),
        source=SourceConfig(adapter="piaotia", toc_url="https://example.com/toc"),
        providers={"gemini": ProviderSpec(name="gemini", executable=(executable,))},
        stage_routing={"literal_translation": StageRouting(stage="literal_translation", provider="gemini")},
        style_profiles={"default": StyleProfile(key="default", name="default", description="default")},
        raw_config={},
    )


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


class PreflightTests(PinnedTestCase):
    def setUp(self):
        patcher = patch.object(new_preflight, "_git_capture", fake_git)  # the real one starts git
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

    def test_build_preflight_summary_reports_provider_and_git_state(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = preflight_config(root, executable="missing-gemini", research={"status": "drafted"})
        git_state = {"remote get-url origin": (True, "https://example.com/repo.git"), "status --short": (True, " M test.txt")}
        with patch("shutil.which", side_effect=lambda name: None if name == "missing-gemini" else f"/fake/{name}"), \
                patch.dict(GIT_ANSWERS, git_state):
            summary = build_preflight_summary(config)
        self.assertEqual(summary["status"], "blocked")
        self.assertEqual(summary["providers"][0]["provider"], "gemini")
        self.assertIs(summary["providers"][0]["found"], False)
        self.assertTrue(any("Provider executable not found" in item for item in summary["blocking_reasons"]))
        self.assertIs(summary["git"]["in_work_tree"], True)
        self.assertIs(summary["git"]["clean"], False)
        self.assertTrue(any("Working tree is dirty" in item for item in summary["warnings"]))

    def test_build_preflight_summary_ignores_generated_report_changes(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = preflight_config(root, executable="gemini", research={
            "status": "active", "last_reviewed_at": "2026-05-10", "reviewed_by": "tester"})
        git_state = {
            "remote get-url origin": (True, "https://example.com/repo.git"),
            "status --short": (True, "M 07_Reports/preflight_report.md\n"
                                     " M 07_Reports/product_review_batch-ch019-ch023-v1.md"),
        }
        with patch("shutil.which", side_effect=lambda name: f"/fake/{name}"), patch.dict(GIT_ANSWERS, git_state):
            summary = build_preflight_summary(config)
        self.assertEqual(summary["status"], "ready")
        self.assertIs(summary["git"]["clean"], True)
        self.assertEqual(summary["warnings"], [])
        self.assertEqual(summary["git"]["ignored_generated_changes"], [
            "07_Reports/preflight_report.md",
            "07_Reports/product_review_batch-ch019-ch023-v1.md",
        ])

    def test_preflight_summary_matches_the_old_engine(self):
        cases, masks = [], {}
        for installed in (True, False):
            with patch("shutil.which", side_effect=lambda name: f"/fake/{name}" if installed or name == "git" else None):
                for relative in CONFIGS[:2]:
                    with self.subTest(novel=relative, installed=installed):
                        config = load_app_config(ROOT / relative)
                        summary = new_preflight.build_preflight_summary(config)
                        self.assertEqual(new_preflight.build_preflight_summary(config), summary)
                        self.assertEqual("OpenCode CLI not found in PATH; the Go shim cannot run." in summary["blocking_reasons"],
                                         not installed)
                        self.assertEqual({item["provider"]: item["command"] for item in summary["providers"]},
                                         {name: [*spec.executable, *spec.extra_args] for name, spec in config.providers.items()
                                          if name in {item["provider"] for item in summary["providers"]}})
                        self.assertEqual((summary["workspace_root"], summary["config_path"], summary["research_readiness"]),
                                         (str(config.workspace.root), str(config.config_path),
                                          config.research_readiness_summary()))
                        # The rest follows the novel's settings and the folders and sources on this machine.
                        cases.append((f"{relative.split('/')[0]}, installed: {installed}",
                                      {"fields": sorted(summary), "git": summary["git"]}))
                # A whole summary needs a novel that is the same everywhere.
                for status in ("active", "drafted"):
                    root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
                    masks[str(root)] = "<ROOT>"
                    config = preflight_config(root, executable="gemini", research={
                        "status": status, "last_reviewed_at": "2026-05-10", "reviewed_by": "tester"})
                    cases.append((f"invented novel, research: {status}, installed: {installed}",
                                  new_preflight.build_preflight_summary(config)))
        self.assert_pinned(cases, masks)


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

    def test_a_missing_template_folder_is_an_error_before_anything_is_written(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for folder in ("prompts", "00_Templates"):
            templates = root / f"without-{folder}"
            shutil.copytree(ROOT / "novel_engine/templates", templates)
            shutil.rmtree(templates / folder)
            target = root / "new"
            with self.subTest(folder), patch.object(project_setup, "TEMPLATES_DIR", templates):
                with self.assertRaises(FileNotFoundError) as caught:
                    initialize_novel_project(
                        template_config=load_app_config(ROOT / CONFIGS[0]), project_root=target,
                        title="Demo", source_url="https://example.invalid/toc")
                self.assertEqual(str(caught.exception), f"Engine template folder is missing: {templates / folder}")
                self.assertFalse(target.exists())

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
