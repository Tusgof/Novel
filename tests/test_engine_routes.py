"""Check that refinement and QA move on to the fallback route, and when a fallback's PASS counts.

The tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from novel_engine.providers.base import ProviderOutputError
from novel_engine.run.routes import _has_verbatim_adjudication_evidence, run_qa, run_refinement
from novel_engine.types import LiteralDraft, ProviderResponse, QAReport, RefinedDraft, TextBlock


BLOCK = TextBlock(block_id="ch001-assembled", chapter_id="ch001", source_text="Source", source_language="en")
LITERAL = LiteralDraft(block_id=BLOCK.block_id, chapter_id=BLOCK.chapter_id, sentence_pairs=())


def refined(text: str) -> RefinedDraft:
    return RefinedDraft(block_id=BLOCK.block_id, chapter_id=BLOCK.chapter_id, refined_text=text)


class FallbackRouteTests(unittest.TestCase):
    def setUp(self):
        self.config = Mock()
        self.config.stage_routing_for.return_value = SimpleNamespace(model="primary-model")
        self.config.provider_for_stage.return_value = SimpleNamespace(name="primary")
        self.config.fallback_routes_for_stage.return_value = ((SimpleNamespace(name="fallback"), "fallback-model"),)
        # Refinement reads the novel's voice from here.
        self.config.workspace.system = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.config.workspace.system / "lean_voice.md").write_text("voice", encoding="utf-8")

    def run_qa(self, refined_draft: RefinedDraft) -> QAReport:
        return run_qa(config=self.config, block=BLOCK, literal_draft=LITERAL, refined_draft=refined_draft,
                      glossary_subset=[], style_profile_key="default")

    def test_lean_qa_uses_configured_fallback_after_primary_provider_failure(self):
        failure_response = ProviderResponse(
            provider="primary", command=(), stdout="", stderr="empty", returncode=1, model="primary-model")
        fallback_report = QAReport(
            block_id="ch001-assembled",
            chapter_id="ch001",
            passed=True,
            # Garbled in the original test too: after a failed call, a PASS needs no quotes from the text.
            feedback="PASS: `Source` -> `เน\x81เธ\x9bเธฅเน\x81เธฅเน\x89เธง`",
            judge_provider="fallback",
        )

        with patch("novel_engine.run.routes.run_qa_stage", side_effect=[
            ProviderOutputError(failure_response, "primary failed"),
            fallback_report,
        ]) as mocked_qa:
            result = self.run_qa(refined("แปลแล้ว"))

        self.assertIs(result, fallback_report)
        self.assertIs(result.metadata["qa_fallback_used"], True)
        self.assertEqual(result.metadata["qa_route_index"], 1)
        self.assertEqual(mocked_qa.call_count, 2)

    def test_lean_qa_adjudicates_valid_ai_fail_with_configured_fallback(self):
        rejected = QAReport(
            block_id=BLOCK.block_id, chapter_id=BLOCK.chapter_id, passed=False,
            feedback="AI reported an omission.", judge_provider="primary")
        accepted = QAReport(
            block_id=BLOCK.block_id, chapter_id=BLOCK.chapter_id, passed=True,
            feedback="PASS: `Source` -> `Thai output`", judge_provider="fallback")

        with patch("novel_engine.run.routes.run_qa_stage", side_effect=[rejected, accepted]) as mocked_qa:
            result = self.run_qa(refined("Thai output"))

        self.assertIs(result, accepted)
        self.assertIs(result.metadata["qa_fallback_used"], True)
        self.assertTrue(result.metadata["qa_adjudication_failures"])
        self.assertEqual(mocked_qa.call_count, 2)
        self.assertTrue(mocked_qa.call_args_list[1].kwargs["retry_feedback"])

    def test_lean_refinement_uses_configured_fallback_after_primary_provider_failure(self):
        fallback_draft = refined("แปลครบถ้วน")

        with patch("novel_engine.run.routes.run_refine_stage",
                   side_effect=[RuntimeError("primary failed"), fallback_draft]) as mocked_refine:
            result = run_refinement(config=self.config, block=BLOCK, literal_draft=LITERAL, glossary_subset=[],
                                    style_profile_key="default")

        self.assertIs(result, fallback_draft)
        self.assertIs(result.metadata["refinement_fallback_used"], True)
        self.assertEqual(result.metadata["refinement_route_index"], 1)
        self.assertEqual(mocked_refine.call_count, 2)


class AdjudicationEvidenceTests(unittest.TestCase):
    def test_lean_qa_adjudication_requires_verbatim_source_and_thai_evidence(self):
        self.assertTrue(_has_verbatim_adjudication_evidence(
            "PASS: `source phrase` -> `ไทยวลี`", source_text="source phrase here", refined_text="ไทยวลี here"))
        self.assertFalse(_has_verbatim_adjudication_evidence(
            "PASS: the issue is not present", source_text="source phrase", refined_text="ไทยวลี"))


if __name__ == "__main__":
    unittest.main()
