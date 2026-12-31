"""Check scripts/check_output_quality_guardrails.py on small invented chapters."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.support import ROOT, environment_without, load_script


class OutputGuardrailTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        # The script reads its folders from these variables when it loads.
        self.enterContext(patch.dict(os.environ, environment_without("NOVEL_SENTINEL_", "MOONREAD_"), clear=True))
        self.guardrails = load_script("scripts/check_output_quality_guardrails.py")

    def activate_hgd(self) -> None:
        """Select the novel the way a real run does, with its folder inside the temporary workspace."""
        self.guardrails.NOVEL_ROOT = self.root
        self.guardrails.activate_novel({"slug": "horror-game-developer", "folder": "Horror Game Developer"})

    # A real run never calls check_hgd_title_fallbacks, so this is not cover for production.
    def test_hgd_title_fallback_guardrail_flags_english_titles(self):
        """Output guardrail catches HGD English title fallback in output and MoonRead manifest."""
        self.guardrails.HGD = self.root / "Horror Game Developer"
        self.guardrails.MOONREAD = self.root / "MoonRead"

        output_path = self.guardrails.HGD / "05_Output" / "ch001" / "ch001.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text("# Chapter 1 - Prologue\n\nเนื้อหา", encoding="utf-8")

        manifest_path = self.guardrails.MOONREAD / "content/generated/books/horror-game-developer/manifest.json"
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(
            json.dumps({"chapters": [{"id": "ch001", "title": "Chapter 1 - Prologue"}]}, ensure_ascii=False),
            encoding="utf-8",
        )

        issues: list[str] = []
        self.guardrails.check_hgd_title_fallbacks(issues)

        self.assertTrue(any("HGD heading still contains English fallback title marker" in issue for issue in issues))
        self.assertTrue(any("reader title contains English fallback marker" in issue for issue in issues))

    def test_hgd_forbidden_term_guardrail_flags_known_leakage(self):
        """Output guardrail catches HGD glossary leakage reported in published chapters."""
        self.guardrails.HGD = self.root / "Horror Game Developer"
        output_path = self.guardrails.HGD / "05_Output" / "ch149" / "ch149.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text(
            "# ตอนที่ 149\n\nทวิสเต็ดแมน (Twisted Man) เป็น อโนมาลี (Anomaly) และ Squad Leader ยังหลุดอังกฤษ ไคลน์ควรเป็นเคเลน\n\n"
            "โองการ บัญญัติ วาทยากร หัวหน้าหน่วย เจ้าสำนัก โซรัน และคอนดักเตอร์เดี่ยวต้องถูกจับ แต่เควสต์คอนดักเตอร์เป็นคำระบบที่ใช้ได้\n\n"
            "ผมว่าแล้วเชียว ไม่ใช่กูว่าแล้วเชียว และเกมของผมต้องไม่กลายเป็นขกมของผม หรือเป็นต้องไม่กลายเป็นขป็น",
            encoding="utf-8",
        )

        issues: list[str] = []
        self.guardrails.check_absent(output_path, self.guardrails.HGD_FORBIDDEN_ENGLISH_OUTPUT, issues)
        self.guardrails.check_absent_patterns(output_path, self.guardrails.HGD_FORBIDDEN_REGEX_OUTPUT, issues)

        for caught in ("ทวิสเต็ดแมน", "(Twisted Man)", "อโนมาลี", "Squad Leader", "ไคลน์", "โองการ", "บัญญัติ", "วาทยากร",
                       "หัวหน้าหน่วย", "เจ้าสำนัก", "โซรัน", "คอนดักเตอร์", "กู", "ขกมของ", "ขป็น"):
            with self.subTest(caught):
                self.assertTrue(any(caught in issue for issue in issues))
        self.assertFalse(any("เควสต์คอนดักเตอร์" in issue for issue in issues))

    def test_registry_forbidden_output_pattern_guardrail_flags_irs_thai_numerals(self):
        """Registry-driven output guardrail catches IRS Thai numerals in output and MoonRead."""
        self.guardrails.NOVEL_ROOT = self.root
        self.guardrails.MOONREAD = self.root / "MoonRead"
        self.guardrails.REGISTERED_NOVELS = [
            {
                "slug": "infinite-regressor-stories",
                "folder": "Infinite Regressor Stories",
                "output_dir": "05_Output",
                "quality": {
                    "forbidden_output_patterns": [
                        {"pattern": "[๐-๙]", "label": "Thai numeral; IRS output must use Arabic digits"}
                    ]
                },
            }
        ]

        output_path = self.root / "Infinite Regressor Stories" / "05_Output" / "ch004" / "ch004.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text("# บทที่ 4\n\nรอบที่ ๗ และ ๑๐ นาที\n", encoding="utf-8")

        reader_path = self.root / "MoonRead" / "content/generated/books/infinite-regressor-stories/chapters/ch004.md"
        reader_path.parent.mkdir(parents=True)
        reader_path.write_text("# บทที่ 4\n\nรอบที่ ๗\n", encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_registry_forbidden_output_patterns(
            issues,
            scoped_chapters={"ch004"},
            requested_novel="infinite-regressor-stories",
        )

        self.assertEqual(len(issues), 2)
        self.assertTrue(all("Thai numeral; IRS output must use Arabic digits" in issue for issue in issues))

    def test_registry_forbidden_output_pattern_guardrail_flags_standalone_completion_marker(self):
        """Registry-driven guardrail catches provider-invented standalone completion markers."""
        self.guardrails.NOVEL_ROOT = self.root
        self.guardrails.MOONREAD = self.root / "MoonRead"
        self.guardrails.REGISTERED_NOVELS = [
            {
                "slug": "sample-novel",
                "folder": "Sample Novel",
                "output_dir": "05_Output",
                "quality": {
                    "forbidden_output_patterns": [
                        {
                            "pattern": r"(?m)^\s*จบ\s*$",
                            "label": "standalone completion marker leakage",  # printed exactly as written here
                        }
                    ]
                },
            }
        ]

        output_path = self.root / "Sample Novel" / "05_Output" / "ch004" / "ch004.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text("# บทที่ 4\n\nเนื้อหาก่อนหน้า\n\nจบ\n\nเนื้อหาต่อ\n", encoding="utf-8")

        reader_path = self.root / "MoonRead" / "content/generated/books/sample-novel/chapters/ch004.md"
        reader_path.parent.mkdir(parents=True)
        reader_path.write_text("# บทที่ 4\n\nจบ\n", encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_registry_forbidden_output_patterns(
            issues,
            scoped_chapters={"ch004"},
            requested_novel="sample-novel",
        )

        self.assertEqual(len(issues), 2)
        self.assertTrue(all("standalone completion marker leakage" in issue for issue in issues))

    def test_global_thai_numeral_guardrail_flags_product_and_legacy_reader_paths(self):
        """Thai numerals are rejected across registered final output and reader surfaces."""
        self.guardrails.NOVEL_ROOT = self.root
        self.guardrails.MOONREAD = self.root / "MoonRead"
        self.guardrails.REGISTERED_NOVELS = [
            {
                "slug": "deep-sea-embers",
                "folder": "Deep Sea Embers",
                "output_dir": "05_Output",
                "reader": {"legacy_default": True},
            }
        ]

        output_path = self.root / "Deep Sea Embers" / "05_Output" / "ch175" / "ch175.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text("# บทที่ 176\n\nรอบที่ ๑๗๕\n", encoding="utf-8")

        reader_path = self.root / "MoonRead" / "content/generated/chapters/ch175.md"
        reader_path.parent.mkdir(parents=True)
        reader_path.write_text("# บทที่ 176\n\nรอบที่ ๑๗๕\n", encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_thai_numeral_leakage(
            issues,
            scoped_chapters={"ch175"},
            requested_novel="deep-sea-embers",
        )

        self.assertEqual(len(issues), 2)
        self.assertTrue(all("Thai numeral remains" in issue for issue in issues))

    def test_duplicate_title_guardrail_flags_title_like_body_tail(self):
        """Duplicate chapter-title tails are rejected even when they appear late in the body."""
        output_path = self.root / "ch175" / "ch175.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text(
            "# บทที่ 176: เมฆดำปกคลุมเมือง\n\nเนื้อเรื่องปกติ\n\n**[บทที่ 175 เมฆดำปกคลุมเมือง]**\n",
            encoding="utf-8",
        )

        issues: list[str] = []
        self.guardrails.check_duplicate_title_paragraphs(self.root, issues, scoped_chapters={"ch175"})

        self.assertEqual(len(issues), 1)
        self.assertIn("duplicate title-like body paragraph", issues[0])

    def test_output_guardrail_scopes_infinite_regressor_config_path(self):
        """IRS config paths should not accidentally trigger full multi-novel guardrail scans."""
        slug = self.guardrails.requested_novel_slug(
            ["--config", str(ROOT / "Infinite Regressor Stories" / ".system" / "config.yaml")])

        self.assertEqual(slug, "infinite-regressor-stories")

    def test_output_guardrail_scopes_infinite_regressor_novel_argument(self):
        """IRS --novel scope should not run unrelated HGD registry title checks."""
        self.guardrails.NOVEL_ROOT = self.root
        self.guardrails.MOONREAD = self.root / "MoonRead"
        self.guardrails.REGISTERED_NOVELS = [
            {
                "slug": "horror-game-developer",
                "folder": "Horror Game Developers",
                "output_dir": "05_Output",
                "title_policy": {"forbidden_title_markers": ["Chapter"]},
            },
            {
                "slug": "infinite-regressor-stories",
                "folder": "Infinite Regressor Stories",
                "output_dir": "05_Output",
                "quality": {
                    "forbidden_output_patterns": [
                        {"pattern": "[๐-๙]", "label": "Thai numeral; IRS output must use Arabic digits"}
                    ]
                },
            },
        ]

        hgd_path = self.root / "Horror Game Developers" / "05_Output" / "ch001" / "ch001.md"
        hgd_path.parent.mkdir(parents=True)
        hgd_path.write_text("# Chapter 1\n\nHGD backlog that must not affect IRS scope.\n", encoding="utf-8")

        irs_path = self.root / "Infinite Regressor Stories" / "05_Output" / "ch001" / "ch001.md"
        irs_path.parent.mkdir(parents=True)
        irs_path.write_text("# บทที่ 1\n\nรอบที่ 7\n", encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_registry_title_policies(
            issues,
            scoped_chapters={"ch001"},
            requested_novel="infinite-regressor-stories",
        )
        self.guardrails.check_registry_forbidden_output_patterns(
            issues,
            scoped_chapters={"ch001"},
            requested_novel="infinite-regressor-stories",
        )

        self.assertEqual(issues, [])

    def test_hgd_question_placeholder_guardrail_is_source_aware(self):
        """Question placeholders are allowed only when the source intentionally contains them."""
        self.guardrails.NOVEL_ROOT = self.root  # the source is looked up from here
        novel = {"folder": "Horror Game Developer", "raw_dir": "03_Raw"}
        novel_root = self.root / "Horror Game Developer"

        blocked_output = novel_root / "05_Output" / "ch224" / "ch224.md"
        blocked_output.parent.mkdir(parents=True)
        blocked_output.write_text("# ตอนที่ 224\n\n?????????????\n", encoding="utf-8")
        blocked_source = novel_root / "03_Raw" / "ch224" / "source.json"
        blocked_source.parent.mkdir(parents=True)
        blocked_source.write_text(json.dumps({"raw_text": "Guild Master"}), encoding="utf-8")

        allowed_output = novel_root / "05_Output" / "ch085" / "ch085.md"
        allowed_output.parent.mkdir(parents=True)
        allowed_output.write_text("# ตอนที่ 85\n\n[?????]\n", encoding="utf-8")
        allowed_source = novel_root / "03_Raw" / "ch085" / "source.json"
        allowed_source.parent.mkdir(parents=True)
        allowed_source.write_text(json.dumps({"raw_text": "[?????]"}), encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_unapproved_question_placeholders(blocked_output, novel, "ch224", issues)
        self.guardrails.check_unapproved_question_placeholders(allowed_output, novel, "ch085", issues)

        self.assertTrue(any("ch224" in issue and "source has no matching placeholder" in issue for issue in issues))
        self.assertFalse(any("ch085" in issue for issue in issues))

    def test_output_guardrail_flags_metadata_and_broken_ui_markers(self):
        """Output guardrail catches leaked category labels and broken UI bracket formatting."""
        output_path = self.root / "ch219" / "ch219.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text(
            "# ตอนที่ 219\n\nไคล์ (character) เดินมา\n\n(ประตูโค้งสูญค่า)]**",
            encoding="utf-8",
        )

        issues: list[str] = []
        self.guardrails.check_translation_metadata_leakage(self.root, issues)
        self.guardrails.check_malformed_markdown_artifacts(self.root, issues)

        self.assertTrue(any("leaked translation metadata label" in issue for issue in issues))
        self.assertTrue(any("broken UI bracket wrapper" in issue for issue in issues))

    def test_hgd_approved_glossary_guardrail_flags_english_alias_leakage(self):
        """Approved HGD glossary terms must not remain as English parentheticals or UI labels."""
        self.guardrails.HGD = self.root / "Horror Game Developers"
        glossary_path = self.guardrails.HGD / "01_Glossary" / "Dreamwalker.md"
        glossary_path.parent.mkdir(parents=True)
        glossary_path.write_text(
            "---\n"
            "original_term: Dreamwalker\n"
            "thai_term: ดรีมวอล์กเกอร์\n"
            "status: approved\n"
            "aliases: ['Dream Walker']\n"
            "---\n",
            encoding="utf-8",
        )
        bad_glossary_path = self.guardrails.HGD / "01_Glossary" / "Broken.md"
        bad_glossary_path.write_text(
            "---\n"
            "original_term: Broken\n"
            "thai_term: ?????\n"
            "status: approved\n"
            "---\n",
            encoding="utf-8",
        )
        output_path = self.guardrails.HGD / "05_Output" / "ch001" / "ch001.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text(
            "# ตอนที่ 1\n\nดรีมวอล์กเกอร์ (Dreamwalker)\n\n**[Dream Walker]**",
            encoding="utf-8",
        )

        issues: list[str] = []
        self.guardrails.check_hgd_approved_glossary_leakage(self.guardrails.HGD / "05_Output", issues)

        self.assertTrue(any("approved glossary English remains: Dreamwalker" in issue for issue in issues))
        self.assertTrue(any("approved glossary English remains: Dream Walker" in issue for issue in issues))
        self.assertTrue(any("approved glossary term has unusable thai_term" in issue for issue in issues))

    def test_hgd_paragraph_density_guardrail_checks_late_chapters(self):
        """Output guardrail catches dense HGD paragraphs beyond the old ch001-ch035 range."""
        self.guardrails.HGD = self.root / "Horror Game Developer"
        output_path = self.guardrails.HGD / "05_Output" / "ch177" / "ch177.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text("# ตอนที่ 177\n\n" + ("ยาว" * 300), encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_paragraph_density(
            self.guardrails.HGD / "05_Output", issues, max_chars=self.guardrails.MAX_HGD_PARAGRAPH_CHARS)

        self.assertTrue(any("ch177" in issue and "too dense" in issue for issue in issues))

    def test_output_guardrail_compacts_runaway_repeats_for_truncation_ratio(self):
        """Runaway scream length should not make a capped readable output look truncated."""
        source = "เสียงเริ่มขึ้น " + ("ฮ" * 4000) + " แล้วทุกคนหยุดนิ่ง"
        output = "เสียงเริ่มขึ้น " + ("ฮ" * 24) + " แล้วทุกคนหยุดนิ่ง"

        comparable_source = self.guardrails.compact_runaway_repeats(source)
        comparable_output = self.guardrails.compact_runaway_repeats(output)

        self.assertGreater(len(comparable_output) / len(comparable_source), 0.9)

    def test_hgd_required_source_beat_guardrail_flags_missing_time_skip(self):
        """Output guardrail catches the HGD ch022 short time-skip omission."""
        self.activate_hgd()

        source_path = self.guardrails.HGD / "03_Raw" / "ch022" / "source.json"
        source_path.parent.mkdir(parents=True)
        source_path.write_text(
            json.dumps(
                {"raw_text": "I had no time to waste.\n*\nLike that, four days passed.\n*Takakakakaka—*"},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        output_path = self.guardrails.HGD / "05_Output" / "ch022" / "ch022.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text(
            "# ตอนที่ 22 - พัฒนาเกม\n\nผมไม่มีเวลาให้เสียเปล่าอีกแล้ว\n\n*Takakakakaka—*\n",
            encoding="utf-8",
        )

        issues: list[str] = []
        self.guardrails.check_hgd_required_source_beats(issues)

        output_path.write_text(
            "# ตอนที่ 22 - พัฒนาเกม\n\nผมไม่มีเวลาให้เสียเปล่าอีกแล้ว\n\n*และแล้ว สี่วันก็ผ่านไป*\n\n*Takakakakaka—*\n",
            encoding="utf-8",
        )
        resolved_issues: list[str] = []
        self.guardrails.check_hgd_required_source_beats(resolved_issues)

        self.assertTrue(any("four_day_time_skip" in issue for issue in issues))
        self.assertEqual(resolved_issues, [])

    # A real run never calls check_hgd_truncation_against_source, so this is not cover for production.
    def test_hgd_truncation_guardrail_flags_short_output_against_source(self):
        """Output guardrail catches HGD chapters that are much shorter than their source."""
        self.guardrails.HGD = self.root / "Horror Game Developer"

        source_path = self.guardrails.HGD / "03_Raw" / "ch072" / "source.json"
        source_path.parent.mkdir(parents=True)
        source_path.write_text(json.dumps({"raw_text": "source beat. " * 400}, ensure_ascii=False), encoding="utf-8")

        output_path = self.guardrails.HGD / "05_Output" / "ch072" / "ch072.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text("# ตอนที่ 72 - เด็กหญิงตัวน้อย\n\nข้อความสั้นมาก แต่", encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_hgd_truncation_against_source(issues)

        self.assertTrue(any("output appears truncated versus source" in issue for issue in issues))
        self.assertTrue(any("output appears to end mid-sentence" in issue for issue in issues))

    def test_hgd_pronoun_policy_guardrail_flags_seth_drift(self):
        """Output guardrail catches known HGD Seth pronoun drift in published chapters."""
        self.activate_hgd()

        output_path = self.guardrails.HGD / "05_Output" / "ch010" / "ch010.md"
        output_path.parent.mkdir(parents=True)
        output_path.write_text("# ตอนที่ 10\n\nฉันควรกลับไปพักที่บ้านสักหน่อย\n", encoding="utf-8")

        issues: list[str] = []
        self.guardrails.check_hgd_pronoun_policy(issues)

        output_path.write_text("# ตอนที่ 10\n\nผมควรกลับไปพักที่บ้านสักหน่อย\n", encoding="utf-8")
        resolved_issues: list[str] = []
        self.guardrails.check_hgd_pronoun_policy(resolved_issues)

        self.assertTrue(any("first-person drift marker" in issue for issue in issues))
        self.assertEqual(resolved_issues, [])


if __name__ == "__main__":
    unittest.main()
