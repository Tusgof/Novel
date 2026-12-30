"""Check tracked data that no program checks: the novel registry and some glossary notes."""

from __future__ import annotations

import json
import unittest

from tests.support import ROOT


HGD_GLOSSARY = ROOT / "Horror Game Developers/01_Glossary"


class WorkspaceDataTests(unittest.TestCase):
    def test_novel_registry_defines_shared_and_per_novel_layers(self):
        registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))

        self.assertIs(registry["shared_quality"]["title_sidecar_required_for_named_source_title"], True)
        self.assertEqual(registry["shared_quality"]["reader_blurb_min_translated_chapters"], 60)
        novels = {novel["slug"]: novel for novel in registry["novels"]}
        self.assertLessEqual({"deep-sea-embers", "horror-game-developer"}, novels.keys())
        self.assertIs(novels["deep-sea-embers"]["title_policy"]["named_chinese_source_titles_require_sidecar"], True)
        self.assertEqual(novels["horror-game-developer"]["title_policy"]["normalizer"], "hgd_title_map")
        self.assertEqual(novels["horror-game-developer"]["quality"]["truncation_min_ratio"], 0.45)
        for slug, novel in novels.items():
            with self.subTest(novel=slug):
                reader = novel["reader"]
                self.assertEqual(novel["output_dir"], "05_Output")
                if reader["last_chapter"] > 0:  # a novel with nothing published yet stays disabled
                    self.assertIs(reader["enabled"], True)
                if "synopsis" in reader:  # a novel may go without one, but not without saying where it came from
                    self.assertTrue(reader["synopsis"])
                    self.assertTrue(reader["synopsis_source_url"].startswith("https://"))
                    self.assertTrue(reader["synopsis_source_note"])

    def test_hgd_kaelen_glossary_note_body_matches_approved_thai_term(self):
        text = (HGD_GLOSSARY / "Kaelen.md").read_text(encoding="utf-8")

        self.assertIn("thai_term: เคเลน", text)
        self.assertIn("Use `เคเลน` consistently", text)
        self.assertNotIn("Use `แคเลน` consistently", text)

    def test_hgd_glossary_notes_record_rejected_variants_for_ch132_terms(self):
        expectations = {
            "Sarah.md": ("thai_term: ซาราห์", "ซาร่าห์"),
            "Sarah Sorloth.md": ("thai_term: ซาราห์ ซอร์ลอธ", "ซาร่าห์ ซอร์ลอธ"),
            "Hoarding Department.md": ("thai_term: แผนกกักเก็บ", "แผนกสะสม"),
            "Collection Department.md": ("thai_term: แผนกรวบรวม", "แผนกจัดเก็บ"),
        }

        for filename, (thai_term, rejected_variant) in expectations.items():
            with self.subTest(filename):
                text = (HGD_GLOSSARY / filename).read_text(encoding="utf-8")
                self.assertIn(thai_term, text)
                self.assertIn("rejected_variants:", text)
                self.assertIn(f"  - {rejected_variant}", text)

    def test_rezero_emilia_glossary_rejects_observed_typo(self):
        note = ROOT / "Re Zero Watching Him Die Again and Again/01_Glossary/Emilia.md"
        text = note.read_text(encoding="utf-8")

        self.assertIn("thai_term: เอมิเลีย", text)
        self.assertIn("rejected_variants:", text)
        self.assertIn("  - เอมิเลา", text)


if __name__ == "__main__":
    unittest.main()
