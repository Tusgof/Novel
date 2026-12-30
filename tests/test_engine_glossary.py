"""Check how glossary notes are read, matched against a source, and proposed after a chapter.

The tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from novel_engine.glossary import parse_glossary_note
from novel_engine.run.glossary_terms import (
    chapter_glossary_subset, project_glossary_terms, promote_reviewed_candidates, review_proposed_candidates,
)
from novel_engine.types import GlossaryEntry, TextBlock


# Three garbled texts from the original test: any texts do, as long as the two for Gaon differ.
GAON = "\u0e40\u0e18\x81\u0e40\u0e18\u0e12\u0e40\u0e18\u0e0d\u0e40\u0e18\u0e0d\u0e40\u0e18\x99"
OTHER_GAON = "\u0e40\u0e18\x81\u0e40\u0e18\u0e12\u0e40\u0e18\u0e0d\u0e40\u0e18\x99"
SELENA = "\u0e40\u0e19\u20ac\u0e40\u0e18\x8b\u0e40\u0e19\u20ac\u0e40\u0e18\u0e05\u0e40\u0e18\x99\u0e40\u0e19\x88\u0e40\u0e18\u0e12"


class GlossaryNoteTests(unittest.TestCase):
    def test_parse_glossary_note_accepts_utf8_bom(self):
        note_path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "Sarah.md"
        note_path.write_text(
            "\ufeff---\n"
            "type: glossary-term\n"
            "original_term: Sarah\n"
            "thai_term: ซาราห์\n"
            "status: approved\n"
            "aliases: []\n"
            "rejected_variants:\n"
            "  - ซาร่าห์\n"
            "source_language: en\n"
            "category: character\n"
            "---\n"
            "\n"
            "Use `ซาราห์` consistently.\n",
            encoding="utf-8",
        )

        entry = parse_glossary_note(note_path)

        self.assertIsNotNone(entry)
        self.assertEqual(entry.original_term, "Sarah")
        self.assertEqual(entry.thai_term, "ซาราห์")
        self.assertEqual(entry.rejected_variants, ("ซาร่าห์",))


class SourceTermTests(unittest.TestCase):
    def test_resolve_glossary_subset_does_not_match_alphabetic_terms_inside_words(self):
        entry = GlossaryEntry(
            original_term="Enter", thai_term="ปุ่ม Enter", category="item", status="approved", aliases=("[Enter]",))
        glossary_index = {"Enter": entry, "[Enter]": entry}

        entering_block = TextBlock(
            block_id="ch001-block-001", chapter_id="ch001",
            source_text="Entering the orphanage, I closed the door behind me.")
        self.assertEqual(chapter_glossary_subset(entering_block, glossary_index), [])

        key_block = TextBlock(
            block_id="ch001-block-002", chapter_id="ch001", source_text="Press [Enter] to continue.")
        matched = chapter_glossary_subset(key_block, glossary_index)
        self.assertEqual([entry.original_term for entry in matched], ["Enter"])

    def test_lean_glossary_projection_replaces_longest_terms_and_preserves_boundaries(self):
        entries = [
            GlossaryEntry(original_term="黑猫", thai_term="แมวดำ", category="character", status="approved"),
            GlossaryEntry(original_term="猫", thai_term="แมว", category="term", status="approved"),
            GlossaryEntry(original_term="Enter", thai_term="ปุ่ม Enter", category="item", status="approved"),
        ]

        projected, replacements = project_glossary_terms(
            "黑猫看到猫。Entering is not a key. Press Enter to continue.", entries)

        self.assertEqual(projected, "แมวดำ看到แมว。Entering is not a key. Press ปุ่ม Enter to continue.")
        self.assertEqual([item["source_term"] for item in replacements], ["Enter", "黑猫", "猫"])


class ProposedTermTests(unittest.TestCase):
    def test_lean_glossary_review_requires_source_and_final_evidence(self):
        result = review_proposed_candidates(
            candidates=[
                {"original_term": "Gaon", "observed_thai": "กาออน", "category": "character"},
                {"original_term": "Missing", "observed_thai": "ไม่มี", "category": "term"},
            ],
            source_text="Gaon entered the arena.",
            final_text="กาออนเดินเข้าสู่สนามประลอง",
        )

        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(result["accepted"][0]["review_status"], "accepted_for_proposal")
        self.assertEqual(result["rejected"][0]["review_reason"], "source_evidence_missing")
        self.assertEqual(result["promoted_to_glossary"], 0)

    def test_lean_glossary_promotion_is_experiment_only_and_rejects_conflicts(self):
        glossary = {
            "Gaon": GlossaryEntry(original_term="Gaon", thai_term=GAON, category="character", status="approved"),
        }
        candidate = {"category": "character", "confidence": "high", "chapter_id": "ch001"}

        promoted, decisions = promote_reviewed_candidates(
            review={"accepted": [
                {"original_term": "Selena", "observed_thai": SELENA, **candidate},
                {"original_term": "Gaon", "observed_thai": OTHER_GAON, **candidate},
            ]},
            glossary=glossary,
        )

        self.assertEqual([entry.original_term for entry in promoted], ["Selena"])
        self.assertEqual(glossary["Selena"].status, "approved")
        self.assertIs(glossary["Selena"].metadata["experiment_only"], True)
        self.assertTrue(any(item.get("promotion_reason") == "conflicts_with_existing_glossary" for item in decisions))


if __name__ == "__main__":
    unittest.main()
