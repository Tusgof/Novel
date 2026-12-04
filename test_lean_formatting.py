from __future__ import annotations

import re
import unittest

from novel_pipeline.lean import _split_lean_long_paragraphs


def signature(text: str) -> str:
    return re.sub(r"\s+", "", text)


class LeanDenseParagraphTests(unittest.TestCase):
    def test_short_paragraph_is_unchanged(self):
        text = "บรรทัดสั้น\nบรรทัดสั้นอีกบรรทัด"
        self.assertEqual(_split_lean_long_paragraphs(text), text)

    def test_long_paragraph_splits_at_existing_lines_and_preserves_content(self):
        lines = [f"บรรทัดที่ {index} " + "ก" * 180 for index in range(6)]
        text = "\n\n".join(["\n".join(lines), "paragraph ปกติ"])
        result = _split_lean_long_paragraphs(text, max_len=700)
        self.assertEqual(signature(result), signature(text))
        self.assertIn("\n\nparagraph ปกติ", result)
        for paragraph in result.split("\n\n"):
            self.assertLessEqual(len(paragraph), 700)

    def test_long_unbroken_line_falls_back_to_sentence_split(self):
        line = " ".join(["ประโยคยาว" * 20] * 4)
        result = _split_lean_long_paragraphs(line, max_len=700)
        self.assertEqual(signature(result), signature(line))
        self.assertGreater(len(result.split("\n\n")), 1)

    def test_split_is_idempotent(self):
        lines = [f"บรรทัด {index} " + "ข" * 200 for index in range(4)]
        once = _split_lean_long_paragraphs("\n".join(lines), max_len=700)
        twice = _split_lean_long_paragraphs(once, max_len=700)
        self.assertEqual(once, twice)


if __name__ == "__main__":
    unittest.main()
