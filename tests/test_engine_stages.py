"""Check the ported stage helpers, block splitting and text repairs.

Most tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

import re
import unittest

from novel_engine.checks import apply_source_script_annotation_repairs
from novel_engine.novel_rules import apply_tdu_repairs
from novel_engine.stages.format import split_long_paragraphs
from novel_engine.stages.helpers import format_glossary_subset
from novel_engine.stages.refine import _clean_refined_output
from novel_engine.stages.translate import parse_literal_pairs
from novel_engine.text_utils import split_blocks
from novel_engine.types import GlossaryEntry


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


if __name__ == "__main__":
    unittest.main()
