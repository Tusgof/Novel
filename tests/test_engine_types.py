"""Check the settings types: routes, style profiles, the execution policy and the research profile.

The tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

import unittest

from novel_engine.types import ExecutionPolicy, ResearchProfile, StageRouting, StyleProfile


class StageRoutingTests(unittest.TestCase):
    def test_stage_routing_parses_scan_budget_fields(self):
        """StageRouting.from_mapping parses max_calls_per_scan and max_failures_per_scan."""
        routing = StageRouting.from_mapping("term_extraction", {
            "provider": "gemini", "model": "pro", "max_calls_per_scan": 3, "max_failures_per_scan": 1})
        self.assertEqual(routing.max_calls_per_scan, 3)
        self.assertEqual(routing.max_failures_per_scan, 1)

        without_fields = StageRouting.from_mapping("term_extraction", {"provider": "gemini"})
        self.assertIsNone(without_fields.max_calls_per_scan)
        self.assertIsNone(without_fields.max_failures_per_scan)

        provider_only = StageRouting.from_mapping("term_extraction", "gemini")
        self.assertIsNone(provider_only.max_calls_per_scan)
        self.assertIsNone(provider_only.max_failures_per_scan)


class StyleProfileTests(unittest.TestCase):
    def test_style_profile_from_mapping_parses_structured_fields_and_legacy_description(self):
        """Style profiles keep structured fields and still fall back to old description-only text."""
        profile = StyleProfile.from_mapping("deep_sea_embers", {
            "name": "deep-sea-embers-thai",
            "description": "Nautical dark fantasy style for Deep Sea Embers.",
            "genre_label": "dark fantasy",
            "tone": "eerie, mysterious",
            "naming_notes": "Keep ship names stable.",
            "narration_density": "moderate",
            "glossary_categories": ["character", "ship"],
            "qa_criteria": ["Preserve maritime dread", "Avoid cultivation diction"],
            "prose_guidelines": {"tone": "restrained"},
        })
        self.assertEqual(profile.key, "deep_sea_embers")
        self.assertEqual(profile.name, "deep-sea-embers-thai")
        self.assertEqual(profile.genre_label, "dark fantasy")
        self.assertEqual(profile.tone, "eerie, mysterious")
        self.assertEqual(profile.naming_notes, "Keep ship names stable.")
        self.assertEqual(profile.narration_density, "moderate")
        self.assertEqual(profile.glossary_categories, ("character", "ship"))
        self.assertEqual(profile.qa_criteria, ("Preserve maritime dread", "Avoid cultivation diction"))
        self.assertEqual(profile.metadata, {"prose_guidelines": {"tone": "restrained"}})
        self.assertEqual(profile.instruction_text(), (
            "Genre label: dark fantasy\n"
            "Tone: eerie, mysterious\n"
            "Naming notes: Keep ship names stable.\n"
            "Narration density: moderate\n"
            "Glossary categories: character, ship\n"
            "QA criteria: Preserve maritime dread; Avoid cultivation diction"
        ))

        legacy = StyleProfile.from_mapping("legacy", {"name": "legacy-style", "description": "Legacy prose only."})
        self.assertEqual(legacy.instruction_text(), "Legacy prose only.")


class ExecutionPolicyTests(unittest.TestCase):
    def test_execution_policy_stage_limits_require_explicit_concurrency_enablement(self):
        """Configured stage limits are inert until concurrency is explicitly enabled."""
        conservative = ExecutionPolicy(
            concurrency_enabled=False, stage_concurrency={"formatting": 2, "translating": 3})
        self.assertEqual(conservative.limit_for_stage("formatting"), 1)
        self.assertEqual(conservative.limit_for_stage("translating"), 1)
        self.assertEqual(conservative.limit_for_stage("qa"), 1)

        enabled = ExecutionPolicy(
            concurrency_enabled=True, stage_concurrency={"formatting": 2, "translating": 3})
        self.assertEqual(enabled.limit_for_stage("formatting"), 2)
        self.assertEqual(enabled.limit_for_stage("translating"), 3)
        self.assertEqual(enabled.limit_for_stage("qa"), 1)
        self.assertIs(enabled.sentinel_blocks_runtime(), False)
        self.assertIs(enabled.stop_on_provider_failure, False)

        sentinel_blocking = ExecutionPolicy.from_mapping({"sentinel": {"mode": "blocking", "fail_on": "major"}})
        self.assertEqual(sentinel_blocking.sentinel_mode, "blocking")
        self.assertEqual(sentinel_blocking.sentinel_fail_on, "major")
        self.assertIs(sentinel_blocking.sentinel_blocks_runtime(), True)


class ResearchProfileTests(unittest.TestCase):
    def test_research_profile_readiness_classification(self):
        """Research profile readiness is status-aware and reports missing fields."""
        filled = {
            "title": "Deep Sea Embers",
            "source_url": "https://example.com/original",
            "synopsis": "Nautical dark fantasy with a slow-burn mystery.",
            "tags": ["nautical dark fantasy", "mystery"],
            "style_notes": "Blend eerie maritime atmosphere with grounded reactions.",
            "reader_expectations": "Expect slow-burn reveals and practical protagonist logic.",
            "review_summary": "Reviews emphasize atmosphere, mystery, and immersive worldbuilding.",
            "terminology": ["ember", "abyss"],
            "reference_links": ["https://example.com/review"],
        }

        pending_summary = ResearchProfile.from_mapping({**filled, "status": "pending"}).readiness_summary()
        self.assertEqual(pending_summary["status"], "pending")
        self.assertEqual(pending_summary["readiness"], "blocked")
        self.assertIs(pending_summary["translation_ready"], False)
        self.assertIs(pending_summary["bounded_translation_ready"], False)
        self.assertIs(pending_summary["fetch_ready"], True)
        self.assertIs(pending_summary["glossary_scan_ready"], True)
        self.assertEqual(pending_summary["required_fields"], ["title", "source_url"])
        self.assertEqual(pending_summary["missing_fields"], [])
        self.assertTrue(pending_summary["next_safe_action"].startswith("Fill synopsis"))

        drafted_summary = ResearchProfile.from_mapping({**filled, "status": "drafted"}).readiness_summary()
        self.assertEqual(drafted_summary["status"], "drafted")
        self.assertEqual(drafted_summary["readiness"], "degraded")
        self.assertIs(drafted_summary["translation_ready"], False)
        self.assertIs(drafted_summary["bounded_translation_ready"], True)
        self.assertEqual(
            drafted_summary["required_fields"], ["title", "source_url", "synopsis", "tags", "style_notes"])
        self.assertEqual(drafted_summary["missing_fields"], [])
        self.assertTrue(drafted_summary["warnings"])

        active_summary = ResearchProfile.from_mapping({
            **filled, "status": "active", "last_reviewed_at": "2026-04-29T00:00:00+07:00", "reviewed_by": "Codex",
        }).readiness_summary()
        self.assertEqual(active_summary["status"], "active")
        self.assertEqual(active_summary["readiness"], "ready")
        self.assertIs(active_summary["translation_ready"], True)
        self.assertIs(active_summary["bounded_translation_ready"], True)
        self.assertEqual(active_summary["required_fields"][-2:], ["last_reviewed_at", "reviewed_by"])
        self.assertEqual(
            active_summary["review"], {"last_reviewed_at": "2026-04-29T00:00:00+07:00", "reviewed_by": "Codex"})


if __name__ == "__main__":
    unittest.main()
