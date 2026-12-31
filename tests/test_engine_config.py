"""Check that the engine loads every novel's settings."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from novel_engine.config import ConfigError, load_app_config, resolve_provider_command
from novel_engine.types import ProviderSpec, StageRouting
from tests.support import CONFIGS, ROOT


spec = importlib.util.spec_from_file_location("novel_engine_go_shim", ROOT / "scripts/opencode_provider_shim.py")
shim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shim)
HAIKU = "opencode-go/claude-haiku-5-5"
DEEPSEEK = "opencode-go/deepseek-v4.1-flash"


class ConfigTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()

    def _add_shared_helper(self):
        (self.tmp / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/opencode_provider_shim.py", self.tmp / "scripts/opencode_provider_shim.py")

    def test_each_registered_novel_uses_lean_and_its_own_context(self):
        for relative_config in CONFIGS:
            config = load_app_config(ROOT / relative_config)
            self.assertEqual(config.raw_config.get("pipeline_engine"), "lean")
            self.assertEqual(config.workspace.root.name, relative_config.split("/")[0])
            for provider in config.providers.values():
                self.assertEqual(provider.working_dir, config.workspace.root.resolve())
                for token in provider.executable:
                    if token.lower().endswith(".py"):
                        self.assertTrue(Path(token).exists(), token)
                        if config.novel_id != "deep-sea-embers":
                            self.assertNotIn("Deep Sea Embers", str(Path(token)))

    def test_tdu_fallbacks_stay_on_the_approved_go_models(self):
        config = load_app_config(ROOT / "Ten Day Ultimatum/.system/config.yaml")
        self.assertEqual(config.providers["claude"].working_dir, config.workspace.root.resolve())
        for stage in ("term_extraction", "literal_translation", "refinement"):
            routes = config.fallback_routes_for_stage(stage)
            self.assertTrue(routes)
            self.assertTrue(all(provider.name == "opencode_go" for provider, _ in routes))
        self.assertEqual(config.stage_routing_for("project_setup").provider, "opencode_go")
        self.assertEqual(config.stage_routing_for("fetch").provider, "opencode_go")

    def test_sibling_provider_helper_is_rejected(self):
        with self.assertRaises(ConfigError):
            resolve_provider_command(
                ("python", r"..\Deep Sea Embers\scripts\openrouter_provider_shim.py"),
                novel_root=ROOT / "One Hit Kill Swordmaster",
                workspace_root=ROOT,
            )

        with self.assertRaises(ConfigError):
            resolve_provider_command(
                ("D:" + r"\\Fixture\\Deep Sea Embers\\scripts\\openrouter_provider_shim.py",),
                novel_root=ROOT / "One Hit Kill Swordmaster",
                workspace_root=ROOT,
            )

    def test_shared_provider_helper_resolves_at_workspace_root(self):
        command = resolve_provider_command(
            ("python", r"..\scripts\openrouter_provider_shim.py"),
            novel_root=ROOT / "One Hit Kill Swordmaster",
            workspace_root=ROOT,
        )
        self.assertEqual(Path(command[1]), ROOT / "scripts" / "openrouter_provider_shim.py")

    def test_all_registered_novels_route_only_to_go_with_task_specific_reasoning(self):
        registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
        expected = {
            "term_extraction": f"{HAIKU}#low",
            "term_suggestion": f"{HAIKU}#medium",
            "literal_translation": f"{HAIKU}#low",
            "refinement": f"{DEEPSEEK}#high",
            "qa_judge": f"{DEEPSEEK}#high",
            "project_setup": f"{DEEPSEEK}#high",
            "fetch": f"{HAIKU}#low",
        }
        slugs = [novel["slug"] for novel in registry["novels"]]
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertTrue({
            "deep-sea-embers", "horror-game-developer", "infinite-regressor-stories",
            "one-hit-kill-swordmaster", "re-zero-watching-him-die-again-and-again",
            "ten-day-ultimatum",
        } <= set(slugs), "Keep the existing novels; validate every new registry entry too")
        for novel in registry["novels"]:
            config = load_app_config(ROOT / novel["folder"] / ".system/config.yaml")
            for stage, model in expected.items():
                with self.subTest(novel=novel["slug"], stage=stage):
                    route = config.stage_routing_for(stage)
                    self.assertEqual(route.provider, "opencode_go")
                    self.assertEqual(route.model, model)
                    shim.validate_model(model)
                    for provider, fallback in config.fallback_routes_for_stage(stage):
                        self.assertEqual(provider.name, "opencode_go")
                        shim.validate_model(fallback)
            provider = config.provider_for_stage("refinement")
            self.assertEqual(Path(provider.executable[1]), ROOT / "scripts/opencode_provider_shim.py")
            self.assertEqual(provider.prompt_transport, "stdin")
            self.assertEqual(provider.working_dir, config.workspace.root)

    def test_every_registered_novel_loads_and_its_helpers_exist(self):
        registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
        folders = [novel["folder"] for novel in registry["novels"]]
        self.assertLessEqual({relative.split("/")[0] for relative in CONFIGS}, set(folders))
        for novel in registry["novels"]:
            with self.subTest(novel=novel["slug"]):
                config = load_app_config(ROOT / novel["folder"] / ".system/config.yaml")
                self.assertEqual((config.novel_id, config.workspace.root), (novel["slug"], ROOT / novel["folder"]))
                self.assertTrue(config.to_dict()["providers"])
                helpers = [token for provider in config.providers.values()
                           for token in provider.executable if token.lower().endswith(".py")]
                self.assertTrue(helpers)
                for helper in helpers:
                    self.assertTrue(Path(helper).is_file(), helper)
                    self.assertEqual(Path(helper).parent, ROOT / "scripts", helper)

    def test_novel_under_novels_folder_resolves_shared_helper(self):
        novel = ROOT / "One Hit Kill Swordmaster"
        named = {Path(token) for provider in load_app_config(novel / ".system/config.yaml").providers.values()
                 for token in provider.executable if token.endswith(".py")}
        self.assertIn(ROOT / "scripts/opencode_provider_shim.py", named)
        (self.tmp / "scripts").mkdir()
        for helper in named:
            shutil.copyfile(helper, self.tmp / "scripts" / helper.name)
        shutil.copytree(novel / ".system", self.tmp / "novels/ohk/.system")
        config = load_app_config(self.tmp / "novels/ohk/.system/config.yaml")
        resolved = {Path(token) for provider in config.providers.values()
                    for token in provider.executable if token.endswith(".py")}
        self.assertEqual(resolved, {self.tmp / "scripts" / helper.name for helper in named})

    def test_parent_scripts_helper_cannot_escape_the_shared_folder(self):
        # Every target exists, so only the boundary can reject it.
        for folder in ("scripts", "other", "novels/other/scripts", "Sibling/scripts"):
            (self.tmp / folder).mkdir(parents=True)
            (self.tmp / folder / "x.py").touch()
        (self.tmp / "novels/demo").mkdir()
        (self.tmp / "Demo Novel").mkdir()
        for novel, token in (
            ("novels/demo", "../scripts/../other/x.py"),
            ("novels/demo", "..\\scripts\\..\\other\\x.py"),
            ("novels/demo", "../scripts/../novels/other/scripts/x.py"),
            ("novels/demo", "../other/scripts/x.py"),
            ("Demo Novel", "../scripts/../other/x.py"),
            ("Demo Novel", "../../scripts/x.py"),
            ("Demo Novel", "../Sibling/scripts/x.py"),
        ):
            with self.subTest(novel=novel, token=token):
                with self.assertRaisesRegex(ConfigError, "will not use a sibling novel's scripts"):
                    resolve_provider_command(("python3", token), novel_root=self.tmp / novel, workspace_root=self.tmp)

    def test_backslash_helper_path_is_still_accepted(self):
        self._add_shared_helper()
        resolved = resolve_provider_command(("python3", "scripts\\opencode_provider_shim.py"),
                                            novel_root=self.tmp / "Demo Novel", workspace_root=self.tmp)
        self.assertEqual(resolved[1], str((self.tmp / "scripts/opencode_provider_shim.py").resolve()))

    def test_stage_routing_parses_timeout_and_retry(self):
        routing = StageRouting.from_mapping("test", "gemini")  # a bare provider name is still accepted
        self.assertEqual(routing.stage, "test")
        self.assertEqual(routing.provider, "gemini")
        self.assertIsNone(routing.timeout_seconds)
        self.assertIsNone(routing.retry_max_attempts)

        routing = StageRouting.from_mapping("test2", {
            "provider": "claude", "model": "sonnet", "timeout_seconds": 45,
            "retry": {"max_attempts": 1, "initial_delay_seconds": 0, "backoff_multiplier": 1.0,
                      "failure_kinds": ["quota", "timeout"]}})
        self.assertEqual(routing.stage, "test2")
        self.assertEqual(routing.provider, "claude")
        self.assertEqual(routing.model, "sonnet")
        self.assertEqual(routing.timeout_seconds, 45)
        self.assertEqual(routing.retry_max_attempts, 1)
        self.assertEqual(routing.retry_initial_delay_seconds, 0.0)
        self.assertEqual(routing.retry_backoff_multiplier, 1.0)
        self.assertEqual(routing.retry_failure_kinds, ("quota", "timeout"))

        routing = StageRouting.from_mapping("test3", {"provider": "qwen", "retry": {"max_attempts": 2}})
        self.assertEqual(routing.provider, "qwen")
        self.assertEqual(routing.retry_max_attempts, 2)
        self.assertIsNone(routing.retry_initial_delay_seconds)
        self.assertIsNone(routing.retry_backoff_multiplier)
        self.assertIsNone(routing.retry_failure_kinds)

    def test_stage_routing_parses_ordered_fallbacks(self):
        routing = StageRouting.from_mapping("refinement", {
            "provider": "claude", "model": "sonnet", "fallback_provider": "codex", "fallback_model": "gpt-5.4",
            "fallbacks": [{"provider": "codex", "model": "gpt-5.4"}, {"provider": "qwen", "model": "deepseek-reasoner"}]})
        self.assertEqual(routing.fallback_provider, "codex")
        self.assertEqual(routing.fallback_model, "gpt-5.4")
        self.assertEqual(routing.fallbacks, (
            {"provider": "codex", "model": "gpt-5.4"},
            {"provider": "qwen", "model": "deepseek-reasoner"},
        ))

    def test_config_parses_max_command_chars(self):
        self.assertEqual(ProviderSpec.from_mapping("gemini", {"max_command_chars": 1234}).max_command_chars, 1234)
        self.assertEqual(ProviderSpec.from_mapping("gemini", {}).max_command_chars, 24000)
        with self.assertRaisesRegex(ValueError, "max_command_chars must be >= 1000"):
            ProviderSpec.from_mapping("gemini", {"max_command_chars": 500})

    def test_config_refinement_fallback_chain_order(self):
        config = load_app_config(ROOT / "Deep Sea Embers/.system/config.yaml")
        routes = config.fallback_routes_for_stage("refinement")
        self.assertEqual([(spec.name, model) for spec, model in routes], [
            ("opencode_go", "opencode-go/claude-haiku-5-5#high"),
        ])

    def test_production_provider_routing_uses_go_and_local_lean_formatting(self):
        """Active routes use the two approved Go models."""
        term_routing = load_app_config(ROOT / "Deep Sea Embers/.system/config.yaml").stage_routing_for("term_extraction")
        self.assertIsInstance(term_routing.max_calls_per_scan, int)
        self.assertGreater(term_routing.max_calls_per_scan, 0)
        self.assertIsNotNone(term_routing.timeout_seconds)
        self.assertGreaterEqual(term_routing.timeout_seconds, 30)

        expected_models = {
            "term_extraction": "opencode-go/claude-haiku-5-5#low",
            "term_suggestion": "opencode-go/claude-haiku-5-5#medium",
            "literal_translation": "opencode-go/claude-haiku-5-5#low",
            "refinement": "opencode-go/deepseek-v4.1-flash#high",
            "qa_judge": "opencode-go/deepseek-v4.1-flash#high",
        }
        for novel in ("Deep Sea Embers", "Horror Game Developers", "Infinite Regressor Stories",
                      "One Hit Kill Swordmaster", "Re Zero Watching Him Die Again and Again", "Ten Day Ultimatum"):
            with self.subTest(novel=novel):
                config = load_app_config(ROOT / novel / ".system/config.yaml")
                for stage, expected_model in expected_models.items():
                    self.assertEqual(config.stage_routing_for(stage).model, expected_model)
                    self.assertEqual(config.stage_routing_for(stage).provider, "opencode_go")
                self.assertEqual([(spec.name, model) for spec, model in config.fallback_routes_for_stage("qa_judge")], [
                    ("opencode_go", "opencode-go/claude-haiku-5-5#high"),
                ])
                self.assertEqual(config.provider_for_stage("qa_judge").prompt_transport, "stdin")


class InventedNovelConfigTests(unittest.TestCase):
    """Load the settings of an invented novel; these tests existed for the old engine."""

    def load(self, *, research_profile: str | None = None, execution: str = ""):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (root / ".system").mkdir()
        (root / ".system/config.yaml").write_text(
            f"""novel_id: research-novel
vault_root: .
source_language: zh
default_batch_size: 10
chapter_unit: chapters
default_style_profile: default
chunking:
  chinese_character_limit: 600
  non_chinese_word_limit: 5000
{execution}source:
  adapter: piaotia
  toc_url: https://example.com/toc
""",
            encoding="utf-8",
        )
        (root / ".system/style_profiles.yaml").write_text(
            """default:
  name: default
  description: default style
""",
            encoding="utf-8",
        )
        (root / ".system/providers.yaml").write_text(
            """literal_translation:
  provider: gemini
providers:
  gemini:
    executable: gemini
""",
            encoding="utf-8",
        )
        if research_profile is not None:
            (root / "RESEARCH_PROFILE.yaml").write_text(research_profile, encoding="utf-8")
        return load_app_config(root / ".system/config.yaml")

    def test_execution_policy_parses_conservative_concurrency_defaults(self):
        """Concurrency limits can be configured without changing sequential default execution."""
        execution = self.load(execution="""execution:
  concurrency_enabled: false
  stop_on_first_hard_failure: true
  stop_on_provider_failure: true
  stage_concurrency:
    translating: 2
    refining: 2
    qa: 1
    formatting: 2
  artifact_cache:
    mode: report_only
    stages:
      - title_translation
      - term_suggestion
      - translating
  pre_qa_guardrail:
    mode: report_only
    dense_paragraph_warning_chars: 900
  sentinel:
    mode: blocking
    fail_on: major
""").execution
        self.assertIs(execution.concurrency_enabled, False)
        self.assertIs(execution.stop_on_first_hard_failure, True)
        self.assertIs(execution.stop_on_provider_failure, True)
        self.assertEqual(execution.stage_concurrency["translating"], 2)
        self.assertEqual(execution.stage_concurrency["formatting"], 2)
        self.assertEqual(execution.limit_for_stage("translating"), 1)
        self.assertEqual(execution.limit_for_stage("formatting"), 1)
        self.assertEqual(execution.artifact_cache_mode, "report_only")
        self.assertEqual(execution.artifact_cache_stages, ("title_translation", "term_suggestion", "translating"))
        self.assertIs(execution.cache_skips_runtime(), False)
        self.assertEqual(execution.pre_qa_guardrail_mode, "report_only")
        self.assertEqual(execution.pre_qa_dense_paragraph_warning_chars, 900)
        self.assertIs(execution.pre_qa_blocks_runtime(), False)
        self.assertEqual(execution.sentinel_mode, "blocking")
        self.assertEqual(execution.sentinel_fail_on, "major")
        self.assertIs(execution.sentinel_blocks_runtime(), True)

    def test_research_profile_from_config_and_context_text(self):
        """Research profile YAML loads from the workspace root and renders concise context text."""
        config = self.load(research_profile="""schema_version: 1
title: Deep Sea Embers
aliases:
  - 深海余烬
source_url: https://example.com/original
status: active
synopsis: Nautical dark fantasy with a slow-burn mystery.
tags:
  - nautical dark fantasy
  - mystery
style_notes: Blend eerie maritime atmosphere with grounded reactions.
reader_expectations: Expect slow-burn reveals and practical protagonist logic.
review_summary: Reviews emphasize atmosphere, mystery, and immersive worldbuilding.
terminology:
  - ember
  - abyss
reference_links:
  - https://example.com/review
notes: Preserve ship names and source-linked canon.
""")
        self.assertIsNotNone(config.research_profile)
        self.assertEqual(config.research_profile.title, "Deep Sea Embers")
        self.assertEqual(config.research_profile.aliases, ("深海余烬",))
        self.assertEqual(config.research_profile.source_url, "https://example.com/original")
        self.assertEqual(config.research_profile.status, "active")
        self.assertEqual(config.research_context_text(), (
            "Title: Deep Sea Embers\n"
            "Aliases: 深海余烬\n"
            "Source URL: https://example.com/original\n"
            "Synopsis: Nautical dark fantasy with a slow-burn mystery.\n"
            "Tags: nautical dark fantasy, mystery\n"
            "Style notes: Blend eerie maritime atmosphere with grounded reactions.\n"
            "Reader expectations: Expect slow-burn reveals and practical protagonist logic.\n"
            "Review summary: Reviews emphasize atmosphere, mystery, and immersive worldbuilding.\n"
            "Terminology: ember, abyss\n"
            "Notes: Preserve ship names and source-linked canon."
        ))

    def test_research_profile_missing_file_is_visible_but_not_blocking(self):
        """Missing research profile remains readable for old projects but is not translation-ready."""
        config = self.load()

        self.assertIsNone(config.research_profile)
        summary = config.research_readiness_summary()
        self.assertEqual(summary["status"], "missing")
        self.assertIs(summary["present"], False)
        self.assertIs(summary["translation_ready"], False)
        self.assertIs(summary["bounded_translation_ready"], False)
        self.assertIs(summary["fetch_ready"], True)
        self.assertIs(summary["glossary_scan_ready"], True)

    def test_research_profile_config_loads_review_metadata(self):
        """Review metadata is preserved when the research profile is loaded."""
        config = self.load(research_profile="""schema_version: 1
title: Deep Sea Embers
source_url: https://example.com/toc
status: active
synopsis: Nautical dark fantasy with a slow-burn mystery.
tags:
  - nautical dark fantasy
  - mystery
style_notes: Blend eerie maritime atmosphere with grounded reactions.
reader_expectations: Expect slow-burn reveals and practical protagonist logic.
review_summary: Reviews emphasize atmosphere, mystery, and immersive worldbuilding.
last_reviewed_at: 2026-04-29T00:00:00+07:00
reviewed_by: Codex
terminology:
  - ember
  - abyss
reference_links:
  - https://example.com/review
""")

        self.assertIsNotNone(config.research_profile)
        self.assertEqual(config.research_profile.last_reviewed_at, "2026-04-29T00:00:00+07:00")
        self.assertEqual(config.research_profile.reviewed_by, "Codex")
        self.assertIs(config.research_readiness_summary()["translation_ready"], True)

    def test_research_profile_source_url_mismatch_blocks_translation_readiness(self):
        """A drafted profile anchored to a different source URL is not translation-ready."""
        config = self.load(research_profile="""schema_version: 1
title: Deep Sea Embers
source_url: https://example.com/original
status: drafted
synopsis: Nautical dark fantasy with a slow-burn mystery.
tags:
  - nautical dark fantasy
style_notes: Blend eerie maritime atmosphere with grounded reactions.
""")

        summary = config.research_readiness_summary()
        self.assertEqual(summary["status"], "drafted")
        self.assertIs(summary["bounded_translation_ready"], False)
        self.assertIs(summary["translation_ready"], False)
        self.assertTrue(any("source_url does not match" in item for item in summary["blocking_reasons"]))

    def test_research_profile_invalid_status_rejected(self):
        """Invalid research profile status is rejected by config loading."""
        with self.assertRaises(ConfigError) as caught:
            self.load(research_profile="""schema_version: 1
title: Deep Sea Embers
source_url: https://example.com/toc
status: archived
""")
        self.assertIn("Invalid research profile", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
