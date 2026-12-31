"""Check the QA stage: its rules, how it reads the judge's answer and what it puts into the prompt.

The tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from novel_engine.prompts import PromptStore
from novel_engine.providers.base import ProviderOutputError
from novel_engine.stages.qa import run_qa_stage, run_rule_checks
from novel_engine.types import (
    GlossaryEntry, LiteralDraft, LiteralSentencePair, ProviderResponse, RefinedDraft, StyleProfile, TextBlock,
)
from tests.support import ROOT


PROMPTS = PromptStore(ROOT / "prompts/lean")
RENDER = "novel_engine.stages.qa.PromptStore.render"
FOUR_PAIRS = (("s1", "l1"), ("s2", "l2"), ("s3", "l3"), ("s4", "l4"))
RESEARCH_CONTEXT = "Title: Deep Sea Embers\nSource URL: https://example.com/original"


def drafts(source: str, pairs, refined: str, *, block_id: str = "ch001-block-001") -> dict:
    """Return the block, the literal draft and the refined draft that a QA call takes."""
    chapter_id = block_id.split("-")[0]
    return {
        "block": TextBlock(block_id=block_id, chapter_id=chapter_id, source_text=source),
        "literal_draft": LiteralDraft(
            block_id=block_id, chapter_id=chapter_id, source_text=source,
            sentence_pairs=tuple(LiteralSentencePair(source_sentence=a, literal_sentence=b) for a, b in pairs)),
        "refined_draft": RefinedDraft(
            block_id=block_id, chapter_id=chapter_id, refined_text=refined, source_text=source),
    }


def judge(answer: str = "") -> Mock:
    """Return a provider runner that gives this answer."""
    runner = Mock()
    runner.spec.name = "judge"
    runner.run_with_retry.return_value = ProviderResponse(provider="judge", command=("judge",), stdout=answer, returncode=0)
    return runner


def sea_profile() -> StyleProfile:
    return StyleProfile.from_mapping("deep_sea_embers", {
        "name": "deep-sea-embers-thai",
        "genre_label": "dark fantasy",
        "tone": "eerie, mysterious, atmospheric",
        "naming_notes": "Keep ship and place names stable.",
        "narration_density": "moderate",
        "glossary_categories": ["character", "ship"],
        "qa_criteria": ["Preserve maritime dread", "Avoid cultivation diction"],
    })


class RuleTests(unittest.TestCase):
    def test_qa_rules_block_omission_placeholders(self):
        case = drafts("Source", [("Source", "เนื้อหา")], "ย่อหน้าแรก […] ย่อหน้าสุดท้าย", block_id="ch001-assembled")

        findings = run_rule_checks(
            literal_draft=case["literal_draft"], refined_draft=case["refined_draft"], glossary_subset=[])

        self.assertTrue(any(item.code == "omission_placeholder" and item.severity == "error" for item in findings))

    def test_rejected_variant_overlap_does_not_corrupt_approved_term(self):
        """A rejected variant that contains the approved term is not reported where only the approved term stands."""
        entry = GlossaryEntry(
            original_term="Anastasia Hoshin",
            thai_term="อนาสตาเซีย โฮชิน",
            category="character",
            status="approved",
            rejected_variants=("ออนาสตาเซีย โฮชิน",),
        )
        text = "ทางขวาของดัชเชสคืออนาสตาเซีย โฮชินและกลุ่มของเธอ"
        source = "To the duchess's right was Anastasia Hoshin and her group."
        case = drafts(source, [(source, text)], text, block_id="ch008-block-003")

        findings = run_rule_checks(
            literal_draft=case["literal_draft"], refined_draft=case["refined_draft"], glossary_subset=[entry])

        self.assertFalse(any(finding.code == "rejected_glossary_variant" for finding in findings))

    def test_qa_glossary_missing_term_blocks_when_refinement_removed_literal_term(self):
        """Approved glossary terms block when literal draft had the term and refinement removed it."""
        runner = judge()

        report = run_qa_stage(
            config=Mock(), prompt_store=PROMPTS,
            **drafts("source", [("s1", "GLOSSARY_TERM remains in the fog")], "เรือลำนั้นยังคงอยู่ในหมอก",
                     block_id="ch021-block-003"),
            glossary_subset=[GlossaryEntry(
                original_term="SHIP", thai_term="GLOSSARY_TERM", category="vessel", status="approved")],
            provider_runner=runner,
            model="deepseek-reasoner",
            retry_count=0,
        )

        self.assertIs(report.passed, False)
        self.assertEqual(report.judge_provider, "rules")
        self.assertTrue(any(finding.code == "glossary_required_term_missing" for finding in report.findings))
        self.assertTrue(any(finding.code == "glossary_inconsistency" for finding in report.findings))
        self.assertIn("SHIP -> GLOSSARY_TERM", report.feedback)
        runner.run_with_retry.assert_not_called()

    def test_qa_blocks_rejected_glossary_variant(self):
        runner = judge()

        report = run_qa_stage(
            config=Mock(), prompt_store=PROMPTS,
            **drafts("Yellow Sea", [("Yellow Sea", "ทะเลตะวันตก")], "พวกเขาข้ามทะเลเหลืองไป", block_id="ch009-block-001"),
            glossary_subset=[GlossaryEntry(
                original_term="West Sea", thai_term="ทะเลตะวันตก", category="location", status="approved",
                aliases=("Yellow Sea",), rejected_variants=("ทะเลเหลือง",))],
            provider_runner=runner,
        )

        self.assertIs(report.passed, False)
        self.assertTrue(any(finding.code == "rejected_glossary_variant" for finding in report.findings))
        runner.run_with_retry.assert_not_called()


class JudgeAnswerTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch(RENDER, return_value="qa prompt"))

    def test_qa_rule_warning_does_not_block_ai_pass(self):
        """Rule warnings remain visible but do not fail a PASS from the judge."""
        report = run_qa_stage(
            config=Mock(), prompt_store=PROMPTS,
            **drafts("source", FOUR_PAIRS, "เด็กหนุ่มยืนมองทะเลอย่างเงียบงัน", block_id="ch021-block-002"),
            glossary_subset=[GlossaryEntry(
                original_term="Duncan", thai_term="GLOSSARY_TERM", category="character", aliases=("Dunkan",),
                status="approved")],
            provider_runner=judge("PASS: faithful translation with no omissions."),
            model="deepseek-reasoner",
            retry_count=2,
        )

        self.assertIs(report.passed, True)
        self.assertTrue(any(finding.code == "glossary_inconsistency" for finding in report.findings))
        self.assertFalse(any(finding.code == "glossary_required_term_missing" for finding in report.findings))
        self.assertTrue(report.feedback.startswith("PASS"))

    def test_qa_ai_judge_finding_still_blocks(self):
        """AI judge fail lines still block even when rule findings are warnings."""
        report = run_qa_stage(
            config=Mock(), prompt_store=PROMPTS,
            **drafts("source", FOUR_PAIRS, "ดันแคนยืนมองพิธีกรรมด้วยสีหน้าเย็นชาและกล่าวว่าทุกอย่างกำลังผิดพลาด",
                     block_id="ch021-block-002"),
            glossary_subset=[],
            provider_runner=judge("FAIL: omitted the final line."),
            model="deepseek-reasoner",
            retry_count=0,
        )

        self.assertIs(report.passed, False)
        self.assertTrue(any(finding.code == "ai_judge" for finding in report.findings))

    def test_qa_markdown_bold_fail_line_still_blocks(self):
        """AI judge fail lines wrapped in markdown still block."""
        report = run_qa_stage(
            config=Mock(), prompt_store=PROMPTS,
            **drafts("source", [("s1", "l1")], "ข้อความแปล", block_id="ch177-block-001"),
            glossary_subset=[],
            provider_runner=judge("**FAIL: pronoun drift remains.**"),
            model="deepseek-reasoner",
            retry_count=0,
        )

        self.assertIs(report.passed, False)
        self.assertTrue(any(finding.code == "ai_judge" for finding in report.findings))

    def test_qa_stage_rejects_false_missing_supplied_input_response(self):
        """A nonsensical missing-input verdict must use the configured QA fallback route."""
        config = Mock()
        config.style_profile_for_name = Mock(return_value=StyleProfile.from_mapping("default", {}))
        config.research_context_text = Mock(return_value="")
        for verdict in (
            "FAIL: No Thai translation text was provided for comparison.",
            "FAIL: No Thai translation or English source text was provided to judge.",
            "FAIL: No Thai translation or literal draft was provided.",
            "FAIL: The refined Thai translation is missing; only the literal draft is provided.",
        ):
            with self.subTest(verdict):
                with self.assertRaises(ProviderOutputError) as caught:
                    run_qa_stage(
                        config=config, prompt_store=PROMPTS,
                        **drafts("English source", [("English source", "ฉบับแปลตรง")], "ฉบับขัดเกลาภาษาไทย"),
                        glossary_subset=[],
                        provider_runner=judge(verdict),
                    )
                self.assertIn("supplied source or Thai translation input was missing", str(caught.exception))


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.render = self.enterContext(patch(RENDER, return_value="qa prompt"))

    def test_qa_stage_uses_structured_style_instructions(self):
        """QA prompt wiring passes structured style instructions through to the template."""
        profile = sea_profile()
        config = Mock()
        config.style_profile_for_name = Mock(return_value=profile)

        report = run_qa_stage(
            config=config, prompt_store=PROMPTS,
            **drafts("原文。", [("原文。", "สวัสดีครับ")], "สวัสดีครับ"),
            glossary_subset=[],
            provider_runner=judge("PASS: faithful translation with no omissions."),
            model="",
            retry_count=0,
            style_profile_key="deep_sea_embers",
        )

        self.assertIs(report.passed, True)
        config.style_profile_for_name.assert_called_once_with("deep_sea_embers")
        self.assertEqual(self.render.call_args.kwargs["style_instructions"], profile.instruction_text())

    def test_qa_stage_uses_research_context(self):
        """QA prompt wiring passes research context through to the template."""
        config = Mock()
        config.style_profile_for_name = Mock(return_value=sea_profile())
        config.research_context_text = Mock(return_value=RESEARCH_CONTEXT)

        report = run_qa_stage(
            config=config, prompt_store=PROMPTS,
            **drafts("原文。", [("原文。", "สวัสดีครับ")], "สวัสดีครับ"),
            glossary_subset=[],
            provider_runner=judge("PASS: faithful translation with no omissions."),
            model="",
            retry_count=0,
            style_profile_key="deep_sea_embers",
        )

        self.assertIs(report.passed, True)
        self.assertEqual(self.render.call_args.kwargs["research_context"], RESEARCH_CONTEXT)

    def test_qa_stage_does_not_duplicate_source_inside_drafts(self):
        """Long QA prompts keep the refined Thai visible by including source only once."""
        source_text = "SOURCE-MARKER " * 100
        literal_text = "ฉบับแปลตรง"
        refined_text = "ฉบับขัดเกลา"
        config = Mock()
        config.style_profile_for_name = Mock(return_value=StyleProfile.from_mapping("default", {}))
        config.research_context_text = Mock(return_value="")

        report = run_qa_stage(
            config=config, prompt_store=PROMPTS,
            **drafts(source_text, [(source_text, literal_text)], refined_text),
            glossary_subset=[],
            provider_runner=judge("PASS: faithful translation."),
        )

        self.assertIs(report.passed, True)
        prompt_values = self.render.call_args.kwargs
        self.assertEqual(prompt_values["source_block"], source_text)
        self.assertEqual(prompt_values["literal_draft"], literal_text)
        self.assertEqual(prompt_values["refined_draft"], refined_text)
        self.assertNotIn(source_text, prompt_values["literal_draft"])
        self.assertNotIn(source_text, prompt_values["refined_draft"])


if __name__ == "__main__":
    unittest.main()
