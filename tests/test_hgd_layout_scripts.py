"""Check the two layout scripts still kept in Deep Sea Embers/scripts; remove this file together with them."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from tests.support import load_script


class HgdLayoutScriptTests(unittest.TestCase):
    def test_hgd_semantic_format_audit_flags_layout_warnings_without_mutation(self):
        """HGD semantic audit reports layout warnings without judging content as failed."""
        audit = load_script("Deep Sea Embers/scripts/audit_hgd_semantic_format.py")
        paragraph = (
            'เสียงคีย์บอร์ดดังขึ้นในห้องมืด *ตึกตึกตึก—* เสียงฝีเท้าเคลื่อนผ่านด้านหลัง '
            'มันหยุด แล้วความเงียบก็ปิดล้อมทุกอย่าง "เฮ้อ..." ผมพึมพำและพยายามกลั้นหายใจ '
            'สถานการณ์นี้ไม่ปกติเลย ผมต้องออกไปจากที่นี่ให้ได้ก่อนที่บางอย่างจะตามทัน '
            'แสงไฟบนเพดานกะพริบช้า ๆ เหมือนกำลังนับถอยหลัง เสียงฝีเท้านั้นขยับเข้าใกล้อีกครั้ง '
            'และผมก็รู้ว่าถ้าหันกลับไปตอนนี้ ทุกอย่างอาจจบลงทันที'
        )
        findings = audit.audit_paragraph("ch001", 3, paragraph)

        kinds = {finding.kind for finding in findings}
        self.assertIn("inline_italic_in_long_paragraph", kinds)
        self.assertIn("dialogue_or_quote_embedded_in_long_paragraph", kinds)
        self.assertIn("many_beats_in_one_paragraph", kinds)

        panel_findings = audit.audit_paragraph("ch001", 4, "**[ระบบ]**\nข้อความต่อท้ายที่ไม่ควรติดกับ panel")
        self.assertEqual([finding.kind for finding in panel_findings], ["system_panel_not_standalone"])

        report = audit.render_report(findings + panel_findings, first=1, last=1)
        self.assertIn("warning-only audit", report)
        self.assertIn("Do not apply mechanical splitting blindly.", report)

        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp) / "hgd"
            chapter_dir = output_root / "ch001"
            chapter_dir.mkdir(parents=True)
            (chapter_dir / "ch001.md").write_text("# ตอนที่ 1\n\n" + paragraph + "\n", encoding="utf-8")
            self.assertTrue(audit.audit_outputs(root=output_root, first=1, last=1))

    def test_hgd_layout_projection_apply_requires_valid_dry_run(self):
        """Apply script must reject non-valid dry-run summaries before touching output."""
        apply = load_script("Deep Sea Embers/scripts/apply_hgd_layout_projection.py")
        with tempfile.TemporaryDirectory() as tmp:
            dry_root = Path(tmp) / "dry"
            dry_root.mkdir()
            (dry_root / "summary.json").write_text('[{"chapter":"ch001","status":"invalid"}]\n', encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "non-valid chapters"):
                apply.load_validated_dry_run(dry_root, first=1, last=1)


if __name__ == "__main__":
    unittest.main()
