"""Check which title a finished chapter gets, and when a missing or wrong title stops it.

The tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from novel_engine.titles import resolve_chapter_output_title
from novel_engine.types import AppConfig, ChapterSource


class ChapterTitleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.glossary_dir = self.root / "01_Glossary"
        self.glossary_dir.mkdir()

    def config(self, novel_id: str) -> Mock:
        config = Mock(spec=AppConfig)
        config.novel_id = novel_id
        config.workspace = Mock()
        config.workspace.work = self.root / "04_Work"
        config.workspace.glossary_dir = self.glossary_dir
        return config

    def write_title(self, chapter_id: str, thai_title: str, *, encoding: str = "utf-8") -> None:
        path = self.root / "04_Work" / chapter_id / "title.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"thai_title": thai_title}, ensure_ascii=False), encoding=encoding)

    def test_hgd_title_resolver_writes_sidecar_and_blocks_unknown_english_titles(self):
        config = self.config("horror-game-developer")
        source = ChapterSource(
            novel_id="horror-game-developer", chapter_id="ch085", title="Chapter 85 - Second Order [1]",
            source_language="en")

        title = resolve_chapter_output_title(config, "ch085", source)

        sidecar = self.root / "04_Work" / "ch085" / "title.json"
        self.assertEqual(title, "ตอนที่ 85 - ลำดับที่สอง [1]")
        self.assertEqual(json.loads(sidecar.read_text(encoding="utf-8"))["thai_title"], title)

        unknown_source = ChapterSource(
            novel_id="horror-game-developer", chapter_id="ch091", title="Chapter 91 - Unknown New Title",
            source_language="en")
        with self.assertRaises(RuntimeError) as caught:
            resolve_chapter_output_title(config, "ch091", unknown_source)
        self.assertIn("Missing HGD Thai title mapping", str(caught.exception))

    def test_hgd_title_resolver_rejects_sidecar_that_violates_approved_glossary(self):
        (self.glossary_dir / "Velora Art Museum.md").write_text(
            """---
type: glossary-term
original_term: Velora Art Museum
thai_term: พิพิธภัณฑ์ศิลปะเวโลรา
status: approved
aliases:
  - Art Museum
category: location
---
""",
            encoding="utf-8",
        )
        self.write_title("ch037", "ตอนที่ 37 - พิพิธภัณฑ์ศิลปะเวลอรา")
        source = ChapterSource(
            novel_id="horror-game-developer", chapter_id="ch037", title="Chapter 37 - Velora Art Museum [2]",
            source_language="en")

        with self.assertRaises(RuntimeError) as caught:
            resolve_chapter_output_title(self.config("horror-game-developer"), "ch037", source)

        self.assertIn("violates approved glossary", str(caught.exception))
        self.assertIn("พิพิธภัณฑ์ศิลปะเวโลรา", str(caught.exception))

    def test_title_resolver_ignores_nested_short_glossary_term(self):
        for filename, original_term, thai_term in (
            ("紀元.md", "紀元", "ยุคสมัย"),
            ("新紀元.md", "新紀元", "ยุคใหม่"),
        ):
            (self.glossary_dir / filename).write_text(
                f"---\noriginal_term: {original_term}\nthai_term: {thai_term}\nstatus: approved\ncategory: term\n---\n",
                encoding="utf-8",
            )
        self.write_title("ch123", "บทที่ 123: ผู้มาเยือนแห่งยุคใหม่")
        source = ChapterSource(
            novel_id="sample-zh-novel", chapter_id="ch123", title="第123章 新紀元的訪客！", source_language="zh")

        self.assertEqual(
            resolve_chapter_output_title(self.config("sample-zh-novel"), "ch123", source),
            "บทที่ 123: ผู้มาเยือนแห่งยุคใหม่")

    def test_irs_title_resolver_requires_thai_sidecar_for_english_titles(self):
        config = self.config("infinite-regressor-stories")
        source = ChapterSource(
            novel_id="infinite-regressor-stories", chapter_id="ch001", title="Chapter 1 - The Partner Ⅰ",
            source_language="en")

        with self.assertRaises(RuntimeError) as caught:
            resolve_chapter_output_title(config, "ch001", source)
        self.assertIn("Missing IRS Thai title sidecar", str(caught.exception))

        self.write_title("ch001", "ตอนที่ 1 - คู่หู Ⅰ")
        self.assertEqual(resolve_chapter_output_title(config, "ch001", source), "ตอนที่ 1 - คู่หู Ⅰ")

    def test_generic_english_title_resolver_requires_thai_sidecar(self):
        config = self.config("sample-english-novel")
        source = ChapterSource(
            novel_id="sample-english-novel", chapter_id="ch002", title="Chapter 2: Director's Cut",
            source_language="en")

        with self.assertRaises(RuntimeError) as caught:
            resolve_chapter_output_title(config, "ch002", source)
        self.assertIn("Missing Thai title sidecar", str(caught.exception))

        self.write_title("ch002", "บทที่ 2: ฉบับผู้กำกับ")
        self.assertEqual(resolve_chapter_output_title(config, "ch002", source), "บทที่ 2: ฉบับผู้กำกับ")

    def test_resolve_chapter_output_title_requires_sidecar_for_named_chinese_title(self):
        """Chapter assembly must not silently replace real Chinese titles with generic fallback headings."""
        config = self.config("deep-sea-embers")
        chapter_source = ChapterSource(
            novel_id="deep-sea-embers", chapter_id="ch001", title="第一章 那天，起了很大的雾", raw_text="正文",
            source_language="zh")

        with self.assertRaises(RuntimeError) as caught:
            resolve_chapter_output_title(config, "ch001", chapter_source)
        self.assertIn("Missing translated chapter title sidecar", str(caught.exception))

        self.write_title("ch001", "บทที่ 1: วันที่หมอกหนาจัด")
        self.assertEqual(resolve_chapter_output_title(config, "ch001", chapter_source), "บทที่ 1: วันที่หมอกหนาจัด")

        generic_source = ChapterSource(
            novel_id="deep-sea-embers", chapter_id="ch002", title="第二章", raw_text="正文", source_language="zh")
        self.assertEqual(resolve_chapter_output_title(config, "ch002", generic_source), "บทที่ 2")

        self.write_title("ch001", "บทที่ 1: วันที่หมอกหนาจัด", encoding="utf-8-sig")
        self.assertEqual(resolve_chapter_output_title(config, "ch001", chapter_source), "บทที่ 1: วันที่หมอกหนาจัด")


if __name__ == "__main__":
    unittest.main()
