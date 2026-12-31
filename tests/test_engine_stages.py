"""Check the ported stage helpers, block splitting and text repairs.

Most tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

import re
import unittest
from unittest.mock import Mock, patch

from novel_engine.checks import apply_source_script_annotation_repairs
from novel_engine.novel_rules import _TDU_CHAPTER_REPAIR_RULES, _TDU_REPAIR_RULES, apply_tdu_repairs
from novel_engine.prompts import PromptStore
from novel_engine.providers.base import ProviderOutputError
from novel_engine.stages.format import split_long_paragraphs
from novel_engine.stages.helpers import format_glossary_subset
from novel_engine.stages.qa import run_qa_stage
from novel_engine.stages.refine import _clean_refined_output, run_refine_stage
from novel_engine.stages.translate import parse_literal_pairs, run_literal_translation_stage
from novel_engine.text_utils import split_blocks, validate_text_script
from novel_engine.types import (
    GlossaryEntry, LiteralDraft, LiteralSentencePair, ProviderResponse, RefinedDraft, StyleProfile, TextBlock,
)
from tests.support import ROOT


PROMPTS = PromptStore(ROOT / "prompts/lean")
RESEARCH_CONTEXT = "Title: Deep Sea Embers\nSource URL: https://example.com/original"


def _combined(source: str, language: str = "en", **limits: int) -> str:
    return "\n\n".join(block.source_text for block in split_blocks("ch999", source, language, **limits))


class StageHelperTests(unittest.TestCase):
    def test_format_glossary_subset(self):
        formatted = format_glossary_subset([
            GlossaryEntry(original_term="邓肯", thai_term="ดันแคน", category="character", description="Protagonist"),
            GlossaryEntry(original_term="失事船只", thai_term="ซากเรืออับปาง", category="location",
                          description="Abandoned ship"),
        ])
        self.assertIn("ดันแคน", formatted)
        self.assertIn("ซากเรืออับปาง", formatted)
        self.assertIn("character", formatted)

    def test_parse_literal_pairs(self):
        source = "你好。 我很忙。"  # sentences split only where a space follows the full stop
        for stdout in ("สวัสดี\nฉันยุ่งมาก", "你好 => สวัสดี\n我很忙 => ฉันยุ่งมาก", "1: สวัสดี\n2: ฉันยุ่งมาก"):
            with self.subTest(stdout=stdout):
                pairs = parse_literal_pairs(source, stdout)
                self.assertEqual([pair.literal_sentence for pair in pairs], ["สวัสดี", "ฉันยุ่งมาก"])

    def test_refine_cleaner_preserves_story_lines_starting_with_asterisk(self):
        cleaned = _clean_refined_output(
            "*เสียงฝีเท้า—*\n*รีวิวจาก Nightmare Forge Studios แย่มาก*\n**Craft notes\n- note from provider")
        self.assertIn("*เสียงฝีเท้า—*", cleaned)
        self.assertIn("Nightmare Forge Studios", cleaned)
        self.assertNotIn("note from provider", cleaned)

    def test_refinement_cleaner_preserves_story_lists_and_scene_tail(self):
        story = "ก่อนฉาก\n\n- นิรนาม: ใครส่งข้อความมา?\n* ผู้ดูแล: ยินดีต้อนรับ\n\n---\n\nหลังฉาก"
        self.assertEqual(_clean_refined_output(story), story)
        self.assertEqual(_clean_refined_output(story + "\n**Craft notes\n- provider note"), story)

    def test_long_paragraph_splits_at_whitespace_without_sentence_punctuation(self):
        text = " ".join(f"คำทดสอบ{i}" for i in range(80))
        paragraphs = [part for part in split_long_paragraphs(text, max_len=120).split("\n\n") if part.strip()]
        self.assertGreater(len(paragraphs), 1)
        self.assertEqual(" ".join(paragraphs).split(), text.split())
        self.assertTrue(all(len(part) <= 140 for part in paragraphs))


class SplitBlocksTests(unittest.TestCase):
    def test_normalizes_zalgo_sound_effect_source(self):
        source = "Before.\n\n-G̸̢̰͂r̸̗͈͘o̶̻͚̫͊ǫ̴̰̈́̉ȯ̶̻̎̓ö̶̧͖̒ụ̴͔̆͗̕u̶̘̗͓̐ṵ̸͈̀̓̚ȕ̸̺̬͝g̶͖̉̔͗ĥ̴̡̬̳̆! ̶̨̞͖͝\n\nAfter."
        combined = _combined(source, non_zh_limit=1500)
        self.assertIn("Before.", combined)
        self.assertIn("After.", combined)
        self.assertFalse(any("\u0300" <= char <= "\u036f" for char in combined))
        self.assertIsNone(re.search(r"(.)\1{20,}", combined))

    def test_uses_embedded_english_gloss_for_cjk_in_english_source(self):
        combined = _combined("He wrote '有朋自遠方來 (\"friends come from afar\")' with a brush.", non_zh_limit=1500)
        self.assertIn("friends come from afar", combined)
        self.assertNotIn("有朋自遠方來", combined)

    def test_strips_parenthetical_cjk_annotations_for_non_cjk_source(self):
        combined = _combined(
            "The younger twin sister: Cheon Yo-hwa of the hundred tales (千謠話).\n\n"
            "The sovereign word was 'gunju (君主),' but this sentence already explains it.\n\n"
            "Normal prose parentheses (skill) must remain.", non_zh_limit=1500)
        for kept in ("Cheon Yo-hwa of the hundred tales", "gunju", "(skill)"):
            self.assertIn(kept, combined)
        for dropped in ("千謠話", "君主"):
            self.assertNotIn(dropped, combined)

    def test_replaces_quoted_cjk_terms_when_english_meaning_follows(self):
        combined = _combined(
            "The sovereign you think of is 'gunju' as a plain romanized word.\n\n"
            "The sovereign you think of is '군주 (君主),' meaning a ruler whom subordinates serve.\n\n"
            "Our sovereign is '군주 (群主),' meaning the master of a collective.", non_zh_limit=1500)
        for kept in ("'gunju' as a plain romanized word", "is a term meaning a ruler", "is a term meaning the master"):
            self.assertIn(kept, combined)
        for dropped in ("군주", "君主", "群主"):
            self.assertNotIn(dropped, combined)

    def test_keeps_parenthetical_cjk_annotations_for_cjk_source(self):
        self.assertIn("君主", _combined("君主（君主）仍然在原文中。", "zh", zh_limit=1500))

    def test_strips_empty_trailing_footnotes_marker_only(self):
        blocks = split_blocks("ch020", "The story ends here.\n\nFootnotes:", "en", non_zh_limit=500)
        self.assertEqual([block.source_text for block in blocks], ["The story ends here."])
        blocks = split_blocks("ch020", "The story ends here.\n\nFootnotes:\n[1]", "en", non_zh_limit=500)
        self.assertTrue(blocks[0].source_text.endswith("Footnotes:\n[1]"))

    def test_thai_mojibake_in_a_chinese_source_is_rejected(self):
        """Garbled Thai in a Chinese source is refused; the glossary scan of the old engine relied on this."""
        with self.assertRaises(ValueError) as caught:
            validate_text_script("เธชเธฑเธเธเธฒ", "zh")
        message = str(caught.exception)
        self.assertTrue("mojibake" in message or "unexpected characters" in message, message)

    def test_chinese_source_kaomoji_thai_digits_are_not_mojibake(self):
        validate_text_script("胡土豆：٩(๑^o^๑)۶", "zh")  # raises when it takes the text for mojibake


class RepairTests(unittest.TestCase):
    def test_lean_repair_removes_cjk_source_annotations_before_qa(self):
        repaired, repairs = apply_source_script_annotation_repairs(
            "ตัวอักษร 'โย่ว (右 - ขวา)' และ 'ขีดปัดซ้าย (撇)'")
        self.assertNotRegex(repaired, r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
        self.assertIn("ตัวอักษร 'โย่ว'", repaired)
        self.assertEqual(repairs, [{"type": "paren_cjk", "count": "2"}])

    def test_tdu_repair_normalizes_observed_names_and_typos(self):
        repaired, repairs = apply_tdu_repairs(
            "\u0e09\u0e35\u0e0b\u0e35\u0e48\u0e22 \u0e2e\u0e27\u0e32\u0e2d\u0e35\u0e42\u0e21\u0e48 "
            "\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e48\u0e32 \u0e1e\u0e27\u0e01\u0e40\u0e23\u0e08\u0e30 \u0e04\u0e48\u0e2d\u0e19\u0e01 "
            "\u0e40\u0e18\u0e08\u0e30 \u0e40\u0e02\u0e49\u0e32\u0e23\u0e39\u0e49\u0e14\u0e35\u0e27\u0e48\u0e32 "
            "\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e35\u0e48\u0e15\u0e32\u0e25\u0e07 \u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e37\u0e19\u0e2d\u0e22\u0e39\u0e48",
            novel_id="ten-day-ultimatum",
            chapter_id="ch017",
        )
        self.assertIn("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22", repaired)
        self.assertIn("\u0e2b\u0e32\u0e19\u0e2d\u0e35\u0e42\u0e21\u0e48", repaired)
        self.assertIn("\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e32", repaired)
        self.assertIn("\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e32\u0e08\u0e30", repaired)
        self.assertIn("\u0e04\u0e48\u0e2d\u0e19\u0e02\u0e49\u0e32\u0e07", repaired)
        self.assertIn("\u0e40\u0e18\u0e2d\u0e08\u0e30", repaired)
        self.assertIn("\u0e40\u0e02\u0e32\u0e23\u0e39\u0e49\u0e14\u0e35\u0e27\u0e48\u0e32", repaired)
        self.assertIn("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e2b\u0e23\u0e35\u0e48\u0e15\u0e32\u0e25\u0e07", repaired)
        self.assertIn("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e22\u0e37\u0e19\u0e2d\u0e22\u0e39\u0e48", repaired)
        self.assertTrue(repairs)

    def test_tdu_repair_rules_are_scoped_and_idempotent(self):
        """Observed TDU repairs apply only to TDU and record deterministic changes."""
        source, target = _TDU_REPAIR_RULES[0]
        repaired, repairs = apply_tdu_repairs(source, novel_id="ten-day-ultimatum")
        self.assertEqual(repaired, target)
        self.assertEqual(repairs, [{"source": source, "target": target, "count": "1"}])
        self.assertEqual(apply_tdu_repairs(source, novel_id="deep-sea-embers"), (source, []))
        self.assertEqual(apply_tdu_repairs(repaired, novel_id="ten-day-ultimatum"), (repaired, []))

        time_source, time_target = _TDU_CHAPTER_REPAIR_RULES["ch012"][0]
        repaired_time, time_repairs = apply_tdu_repairs(
            time_source, novel_id="ten-day-ultimatum", chapter_id="ch012")
        self.assertEqual(repaired_time, time_target)
        self.assertEqual(time_repairs, [{"source": time_source, "target": time_target, "count": "1"}])
        self.assertEqual(
            apply_tdu_repairs(time_source, novel_id="ten-day-ultimatum", chapter_id="ch014"), (time_source, []))

        cjk_source, cjk_target = _TDU_CHAPTER_REPAIR_RULES["ch013"][0]
        repaired_cjk, _ = apply_tdu_repairs(cjk_source, novel_id="ten-day-ultimatum", chapter_id="ch013")
        self.assertEqual(repaired_cjk, cjk_target)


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


class ProviderStageTests(unittest.TestCase):
    """Run the literal and refinement stages, and QA for its timing, on written answers."""

    def setUp(self):
        self.config = Mock()
        self.config.research_context_text.return_value = ""
        self.config.style_profile_for_name.return_value = StyleProfile.from_mapping("default", {})
        self.runner = Mock()
        self.runner.spec.name = "gemini"

    def answer(self, stdout: str, **fields) -> None:
        self.runner.run_with_retry.return_value = ProviderResponse(
            provider="gemini", command=("gemini",), stdout=stdout, returncode=0, **fields)

    def run_literal(self, source: str, language: str, *, block_id: str = "ch001-block-001", glossary_subset=()):
        """Return the literal draft and the values given to the prompt."""
        block = TextBlock(
            block_id=block_id, chapter_id=block_id.split("-")[0], source_text=source, source_language=language)
        with patch("novel_engine.stages.translate.PromptStore.render", return_value="literal prompt") as render:
            draft = run_literal_translation_stage(
                config=self.config, prompt_store=PROMPTS, block=block, glossary_subset=list(glossary_subset), provider_runner=self.runner)
        return draft, render.call_args.kwargs

    def run_refine(self, style_profile_key: str):
        """Return the refined draft and the values given to the prompt."""
        block = TextBlock(block_id="ch001-block-001", chapter_id="ch001", source_text="原文。")
        literal = LiteralDraft(
            block_id=block.block_id, chapter_id=block.chapter_id,
            sentence_pairs=(LiteralSentencePair(source_sentence="原文。", literal_sentence="สวัสดีครับ"),))
        with patch("novel_engine.stages.refine.PromptStore.render", return_value="refine prompt") as render:
            draft = run_refine_stage(
                config=self.config, prompt_store=PROMPTS, block=block, literal_draft=literal, glossary_subset=[],
                style_profile_key=style_profile_key, provider_runner=self.runner)
        return draft, render.call_args.kwargs

    def test_literal_translation_rejects_truncated_long_output(self):
        """A long source cannot become a tiny Thai literal artifact and reach refinement."""
        self.answer("ข้อความภาษาไทยที่ถูกตัดสั้น")
        with self.assertRaises(ProviderOutputError) as caught:
            self.run_literal("This is a complete source sentence with meaningful story content. " * 40, "en")
        self.assertIn("truncated literal output", str(caught.exception))

    def test_literal_translation_rejects_partial_output_above_old_threshold(self):
        source = "A complete English source sentence with story content. " * 100
        partial = "ฉบับแปลที่ขาดหาย " * 180
        ratio = len(partial) / len(source)
        self.assertTrue(0.35 < ratio < 0.65, ratio)
        self.answer(partial)
        with self.assertRaises(ProviderOutputError) as caught:
            self.run_literal(source, "en", block_id="ch003-block-009")
        self.assertIn("truncated literal output", str(caught.exception))

    def test_literal_translation_stage_uses_research_context(self):
        """Literal translation prompt wiring passes research context through to the template."""
        self.config.research_context_text.return_value = RESEARCH_CONTEXT
        self.answer("สวัสดี")
        result, prompt_values = self.run_literal(
            "原文。", "zh", glossary_subset=[GlossaryEntry(original_term="原文", thai_term="ต้นฉบับ", category="term")])
        self.assertEqual(result.provider, "gemini")
        self.assertEqual(prompt_values["research_context"], RESEARCH_CONTEXT)

    def test_literal_translation_accepts_short_image_caption_filename(self):
        """Short meme/image-caption lines ending in .jpg are valid source text, not mojibake."""
        self.answer("กัปตันเรือผีถึงกับช็อก.jpg。")
        result, _ = self.run_literal("幽灵船长大受震撼.jpg。", "zh", block_id="ch096-block-006")
        self.assertTrue(result.sentence_pairs[0].literal_sentence.endswith(".jpg。"))
        self.assertNotIn("幽灵", result.sentence_pairs[0].literal_sentence)

    def test_refine_stage_uses_structured_style_instructions(self):
        """Refinement prompt wiring passes structured style instructions through to the template."""
        profile = self.config.style_profile_for_name.return_value = sea_profile()
        self.answer("สวัสดีครับ")
        result, prompt_values = self.run_refine("deep_sea_embers")
        self.assertEqual(result.style_profile, "deep_sea_embers")
        self.config.style_profile_for_name.assert_called_once_with("deep_sea_embers")
        self.assertEqual(prompt_values["style_instructions"], profile.instruction_text())

    def test_refine_stage_uses_research_context(self):
        """Refinement prompt wiring passes research context through to the template."""
        self.config.style_profile_for_name.return_value = sea_profile()
        self.config.research_context_text.return_value = RESEARCH_CONTEXT
        self.answer("สวัสดีครับ")
        result, prompt_values = self.run_refine("deep_sea_embers")
        self.assertEqual(result.style_profile, "deep_sea_embers")
        self.assertEqual(prompt_values["research_context"], RESEARCH_CONTEXT)

    def test_provider_stage_results_capture_timing_metadata(self):
        times = {"started_at": "2026-09-16T00:00:00+00:00", "finished_at": "2026-09-16T00:00:10+00:00"}

        self.answer("สวัสดี", duration_seconds=10.0, model="literal-model", **times)
        literal, _ = self.run_literal("Hello.", "en")
        self.assertEqual(literal.metadata["duration_seconds"], 10.0)
        self.assertEqual(literal.metadata["model"], "literal-model")

        self.answer("สวัสดี", duration_seconds=12.0, model="refine-model", **times)
        refined, _ = self.run_refine("default")
        self.assertEqual(refined.metadata["duration_seconds"], 12.0)
        self.assertEqual(refined.metadata["model"], "refine-model")

        self.answer("PASS", duration_seconds=8.0, model="qa-model", **times)
        block = TextBlock(block_id="ch001-block-001", chapter_id="ch001", source_text="Hello.", source_language="en")
        with patch("novel_engine.stages.qa.PromptStore.render", return_value="qa prompt"):
            qa_report = run_qa_stage(
                config=self.config, prompt_store=PROMPTS, block=block, literal_draft=literal, glossary_subset=[], provider_runner=self.runner,
                refined_draft=RefinedDraft(block_id=block.block_id, chapter_id=block.chapter_id, refined_text="สวัสดี"))
        self.assertEqual(qa_report.metadata["duration_seconds"], 8.0)
        self.assertEqual(qa_report.metadata["model"], "qa-model")


if __name__ == "__main__":
    unittest.main()
