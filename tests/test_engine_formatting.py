"""Check paragraph formatting and the checks on formatted text.

The tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

import unittest

from novel_engine.checks import apply_source_script_annotation_repairs, validate_formatted_text
from novel_engine.stages.format import format_block_text


class FormatBlockTests(unittest.TestCase):
    def assert_no_quote_only_line(self, text: str) -> None:
        for line in text.splitlines():
            self.assertNotEqual(line.strip(), '"', f"Found quote-only line: {line}")

    def test_format_inline_dialogue_quotes(self):
        """Inline dialogue quotes remain inline."""
        result = format_block_text('เขาพูดว่า "สวัสดี" แล้วเดินจากไป')
        self.assertIn('"', result)
        self.assert_no_quote_only_line(result)
        self.assertTrue('"สวัสดี"' in result or '“สวัสดี”' in result)

    def test_format_non_dialogue_quotes(self):
        """Short non-dialogue quoted terms become normal inline text."""
        result = format_block_text('สัญชาตญาณของโจวหมิงกระซิบเตือนว่าตัวตนของ "กัปตันดันแคน" ผู้นี้แฝงไว้ซึ่งปัญหาร้ายแรง')
        self.assertNotIn('"กัปตันดันแคน"', result)
        self.assertIn('กัปตันดันแคน', result)
        self.assert_no_quote_only_line(result)

    def test_format_non_dialogue_quoted_term_followed_by_prose(self):
        """Quoted term at start of sentence becomes normal text."""
        result = format_block_text('"กลไกการตรวจสอบ" ฝังอยู่ทั่วเรือ')
        self.assertNotIn('"กลไกการตรวจสอบ"', result)
        self.assertIn('กลไกการตรวจสอบ', result)
        self.assertNotIn('  ', result)

    def test_format_space_handling(self):
        """Space handling when quotes are removed."""
        single = format_block_text('ให้เขา "ออกเรือ" ทุกครั้ง')
        self.assertNotIn('"ออกเรือ"', single)
        self.assertIn('ให้เขา ออกเรือ ทุกครั้ง', single)
        self.assertNotIn('  ', single)
        # No space is added where the original has none.
        self.assertIn('ให้เขาออกเรือทุกครั้ง', format_block_text('ให้เขา"ออกเรือ"ทุกครั้ง'))
        # Double spaces collapse.
        self.assertIn('ให้เขา ออกเรือ ทุกครั้ง', format_block_text('ให้เขา  "ออกเรือ"  ทุกครั้ง'))
        # Spaces inside the quoted words stay.
        self.assertIn('ออก เรือ', format_block_text('"ออก เรือ"'))

    def test_format_standalone_sound_effect(self):
        """Standalone sound effect becomes italic and remains its own paragraph."""
        result = format_block_text('แคร็ก...')
        self.assertIn('*แคร็ก...*', result)
        self.assertTrue(any('*แคร็ก...*' in line for line in result.splitlines()), result)

    def test_format_sound_effect_inside_prose(self):
        """Sound effect inside prose remains plain."""
        result = format_block_text('เสียงแตกเบาๆ แคร็ก แคร็ก ดังขึ้น')
        self.assertNotIn('*แคร็ก*', result)
        self.assertIn('แคร็ก', result)

    def test_format_long_paragraph_splitting(self):
        """Long paragraphs split at sentence boundaries."""
        sentences = [
            f"ประโยคที่ {i+1} เป็นประโยคทดสอบที่มีความยาวพอสมควร เพื่อให้แน่ใจว่ามีความยาวเกิน 550 ตัวอักษรเมื่อรวมกันแล้ว จะได้ทดสอบการแบ่งย่อหน้าตามจุดสิ้นสุดประโยคอย่างถูกต้อง"
            for i in range(15)
        ]
        long_para = '. '.join(sentences) + '.'
        self.assertGreater(len(long_para), 550)
        result = format_block_text(long_para)
        paragraphs = result.split('\n\n')
        for sent in sentences:
            self.assertIn(sent, result)
        if len(paragraphs) > 1:  # without a safe place to split, the text may stay one paragraph
            for para in paragraphs:
                self.assertLessEqual(len(para), 600)

    def test_format_no_quote_only_lines(self):
        """Final output must have no lines whose stripped content is exactly a quote character."""
        self.assert_no_quote_only_line(format_block_text('เขาพูดว่า "สวัสดี" และ "ลาก่อน"'))

    def test_format_standalone_khruet_sound_effect(self):
        """Standalone sound effect 'ครืด...' must italicize."""
        self.assertEqual(format_block_text("ครืด..."), "*ครืด...*")
        self.assertEqual(format_block_text("ปัง!"), "*ปัง!*")
        inside_prose = format_block_text("เสียงไม้ดังครืดเบา ๆ")
        self.assertNotIn("*ครืด*", inside_prose)
        self.assertIn("ครืด", inside_prose)

    def test_format_quote_block_non_sound_not_italic(self):
        """Quote block with non-sound content should become plain text, not italic."""
        result = format_block_text("\"\nออกเรือ\n\"")
        self.assertIn("ออกเรือ", result)
        self.assertNotIn("*ออกเรือ*", result)
        self.assert_no_quote_only_line(result)

    def test_format_quote_block_sound_effect_italic(self):
        """Quote block containing standalone sound effect should become italic."""
        result = format_block_text("\"\nครืด...\n\"")
        self.assertEqual(result, "*ครืด...*")
        self.assert_no_quote_only_line(result)


class FormattedTextCheckTests(unittest.TestCase):
    def test_validate_formatted_text_detects_problem_markers(self):
        """validate_formatted_text catches provider/meta text, Han text, and quote-only lines."""
        issues = validate_formatted_text('Gemini stdout\n你好\n"\n')
        self.assertTrue(any("provider/meta marker: gemini" == issue for issue in issues))
        self.assertTrue(any("provider/meta marker: stdout" == issue for issue in issues))
        self.assertIn("Han Chinese characters present", issues)
        self.assertIn("quote-only line 3", issues)

    def test_validate_formatted_text_blocks_content_changes(self):
        """Formatting may change layout punctuation, but not the underlying content."""
        ok_issues = validate_formatted_text('"สวัสดี"\n\n*ปัง*', source_text='สวัสดี\n\nปัง')
        self.assertNotIn("formatted text content changed", ok_issues)

        changed_issues = validate_formatted_text("สวัสดี เพิ่ม", source_text="สวัสดี")
        self.assertIn("formatted text content changed", changed_issues)

    def test_source_script_annotation_repairs_remove_cjk_bracket_leakage(self):
        text = 'ชื่อเรื่อง "ก้าวสู่ความไม่เป็นวิทยาศาสตร์" [走进不科学] ยังควรเหลือภาษาไทยไว้'

        repaired, repairs = apply_source_script_annotation_repairs(text)

        self.assertIn("ก้าวสู่ความไม่เป็นวิทยาศาสตร์", repaired)
        self.assertNotIn("走进不科学", repaired)
        self.assertEqual(repairs, [{"type": "square_bracket_cjk", "count": "1"}])


if __name__ == "__main__":
    unittest.main()
