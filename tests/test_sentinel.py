"""Mutation checks of the real staged Sentinel, including the reader escape cases."""

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import sentinel_quality_report as sentinel
from tests.support import ROOT, environment_without, load_script


class SemanticDetectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.novel = self.root / "Novel"
        self.glossary = self.novel / "01_Glossary"
        self.glossary.mkdir(parents=True)
        self.reader = self.root / "MoonRead"
        self.registry = {"novels": [{"slug": "deep-sea-embers", "folder": "Novel", "raw_dir": "03_Raw", "output_dir": "05_Output"}]}
        self.registry_path = self.root / "registry.json"
        self.addCleanup(patch.stopall)
        patch.multiple(sentinel, WORKSPACE_ROOT=self.root, MOONREAD_ROOT=self.reader,
                       REGISTRY_PATH=self.registry_path, REPORT_ROOT=self.root / "07_Reports/generated").start()
        patch.dict("os.environ", {"NOVEL_SENTINEL_WORKSPACE_ROOT": str(self.root),
                                  "NOVEL_SENTINEL_REGISTRY_PATH": str(self.registry_path),
                                  "NOVEL_SENTINEL_STAGE_ONLY": "1"}).start()

    def term(self, name, original, thai, rejected=""):
        (self.glossary / f"{name}.md").write_text(
            f"---\noriginal_term: {original}\nthai_term: {thai}\nstatus: approved\ncategory: title\n"
            + (f"rejected_variants:\n  - {rejected}\n" if rejected else "") + "---\n", encoding="utf-8")

    def output(self, chapter, body, source):
        raw = self.novel / "03_Raw" / chapter
        output = self.novel / "05_Output" / chapter
        raw.mkdir(parents=True, exist_ok=True)
        output.mkdir(parents=True, exist_ok=True)
        (raw / "source.json").write_text(json.dumps({"raw_text": source}), encoding="utf-8")
        (output / f"{chapter}.md").write_text(f"# บทที่ {int(chapter[2:])}: เรื่อง\n\n{body}\n", encoding="utf-8")

    def gate(self, chapter):
        self.registry_path.write_text(json.dumps(self.registry), encoding="utf-8")
        return sentinel.generate_sentinel_report(novel=self.registry["novels"][0]["slug"],
                                                chapters=chapter, scope="mutation", fail_on="major", skip_advisory_english=True)

    def test_chinese_required_term_detects_unknown_drift_without_a_denylist(self):
        self.term("审判官", "审判官", "ตุลาการ")
        self.output("ch140", "บุคคลที่เรียกผิดชื่อเดินมา", "审判官走进来。")
        result = self.gate("ch140")
        self.assertTrue(result["failed"])
        self.assertTrue(any(f.category == "glossary_coverage_missing" for f in result["findings"]))
        self.output("ch140", "ตุลาการเดินเข้ามา", "审判官走进来。")
        self.assertFalse(self.gate("ch140")["failed"])

    def test_dse_rejected_variant_cannot_hide_behind_one_correct_occurrence(self):
        self.term("审判官", "审判官", "ตุลาการ", "อินควิสิเตอร์")
        self.output("ch160", "ตุลาการเดินมา แล้วอินควิสิเตอร์ก็นั่งลง", "审判官走进来。")
        self.assertTrue(any(f.category == "glossary_rejected_variant" for f in self.gate("ch160")["findings"]))

    def test_hgd_149_glossary_escape_mutation_fails(self):
        self.registry["novels"][0]["slug"] = "horror-game-developer"
        self.output("ch149", "ทวิสเต็ดแมนยืนอยู่ข้างอโนมาลี", "Twisted Man stood near the Anomaly.")
        self.assertTrue(self.gate("ch149")["failed"])

    def test_fusionpunk_unexpected_cyrillic_fragment_is_blocked_on_real_surface(self):
        self.registry["novels"][0]["slug"] = "a-gacha-addicts-fusionpunk-life"
        self.registry["novels"][0]["quality"] = {"forbidden_output_patterns": [
            {"pattern": "[Ѐ-ԯ]", "label": "unexpected Cyrillic artifact"}]}
        self.output("ch008", "ข้อความที่ мягนุ่ม", "The original contains only English prose.")
        self.assertTrue(self.gate("ch008")["failed"])
        self.output("ch008", "ข้อความที่นุ่ม", "The original contains only English prose.")
        self.assertFalse(self.gate("ch008")["failed"])

    def test_fusionpunk_attributed_turn_and_sibling_regressions_are_context_scoped(self):
        registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
        policy = next(n for n in registry["novels"] if n["slug"] == "a-gacha-addicts-fusionpunk-life")
        self.registry["novels"][0].update(slug=policy["slug"], quality=policy["quality"])
        cases = (
            ("ch024", "“ทดลองกับมนุษย์เหรอ? ฉันยินดีนะ”\n\n“ฉันเปลี่ยนใจแล้ว”", "“ฉันเปลี่ยนใจแล้ว”", "“ผมเปลี่ยนใจแล้ว”"),
            ("ch025", "“วันนี้ฉันก็สนุกนะ”\n\n“กัทส์”\n\n“ครับ?”", "“วันนี้ฉันก็สนุกนะ”", "“วันนี้ผมก็สนุกนะ”"),
            ("ch032", "“แต่ทำไมฉันถึงรู้สึกไม่สบายใจนักนะ...”\n\nมาม่าเซเรสมีด้านขี้ประมาท", "“แต่ทำไมฉันถึงรู้สึกไม่สบายใจนักนะ...”", "“แต่ทำไมผมถึงรู้สึกไม่สบายใจนักนะ...”"),
            ("ch024", "“เพื่อช่วยน้องสาวในนรกแห่งนี้ ผมต้องขายร่างกายถ้าจำเป็น”", "เพื่อช่วยน้องสาว", "เพื่อช่วยพี่สาว"),
            ("ch024", "ผมตอบโต้ความรังเกียจและการดูถูกของไอซิสด้วยไพ่น้องสาวที่กำลังจะตาย", "ไพ่น้องสาว", "ไพ่พี่สาว"),
        )
        for cid, bad, old, new in cases:
            with self.subTest(chapter=cid, rejected=old):
                self.output(cid, bad, "Cedric speaks about his older sister and his own feelings.")
                self.assertTrue(self.gate(cid)["failed"])
                self.output(cid, bad.replace(old, new), "Cedric speaks about his older sister and his own feelings.")
                self.assertFalse(self.gate(cid)["failed"])
                self.output("ch040", bad, "A different speaker uses first person in a different scene.")
                self.assertFalse(self.gate("ch040")["failed"])
        self.output("ch024", "“ฉันยินดีนะ”\n\nเธอให้ความรู้สึกเหมือนน้องสาวมากกว่าพี่สาว", "Isis speaks. Arbel feels more like a younger sister than an older one.")
        self.assertFalse(self.gate("ch024")["failed"])

    def test_hgd_203_and_206_escape_mutations_fail(self):
        self.registry["novels"][0]["slug"] = "horror-game-developer"
        for cid, bad in (("ch203", "กูจะทำเกมนี้"), ("ch206", "เขาเปิด A Twisted Game")):
            with self.subTest(chapter=cid):
                self.output(cid, bad, "Seth opened a game.")
                self.assertTrue(self.gate(cid)["failed"])

    def test_missing_source_is_not_reported_as_semantically_green(self):
        self.output("ch140", "ตุลาการเดินเข้ามา", "审判官走进来。")
        (self.novel / "03_Raw/ch140/source.json").unlink()
        result = self.gate("ch140")
        self.assertTrue(result["failed"])
        report = json.loads(result["json_path"].read_text(encoding="utf-8"))
        self.assertEqual(report["source_coverage"]["status"], "unverified")
        self.assertFalse(report["safe_to_publish"])

    def test_title_only_or_whitespace_source_does_not_count_as_semantic_input(self):
        self.output("ch140", "ตุลาการเดินเข้ามา", "审判官走进来。")
        raw = self.novel / "03_Raw/ch140/source.json"
        for payload in ({"title": "审判官"}, {"title": "审判官", "raw_text": "  \n "}, []):
            with self.subTest(payload=payload):
                raw.write_text(json.dumps(payload), encoding="utf-8")
                self.assertTrue(self.gate("ch140")["failed"])

    def test_partially_missing_product_scope_is_not_a_pass(self):
        self.output("ch140", "ตุลาการเดินเข้ามา", "审判官走进来。")
        self.assertTrue(self.gate("ch140-ch141")["failed"])

    def test_staged_gate_does_not_scan_an_old_reader_copy(self):
        self.term("审判官", "审判官", "ตุลาการ", "อินควิสิเตอร์")
        self.output("ch140", "ตุลาการเดินเข้ามา", "审判官走进来。")
        old = self.reader / "content/generated/books/deep-sea-embers/chapters"
        old.mkdir(parents=True)
        (old / "ch140.md").write_text("อินควิสิเตอร์", encoding="utf-8")
        self.assertFalse(self.gate("ch140")["failed"])

    def test_correct_non_source_term_does_not_require_an_unrelated_glossary_entry(self):
        self.term("other", "见习审判官", "ตุลาการฝึกหัด")
        self.output("ch140", "ชาวบ้านเดินเข้ามา", "一个人走进来。")
        self.assertFalse(self.gate("ch140")["failed"])

    def test_report_major_is_not_safe_and_reruns_preserve_evidence(self):
        finding = sentinel.Finding("major", "test", "fixture", "observed failure")
        first, _ = sentinel.write_reports([finding], scope="same", chapters="ch001", coverage={"status": "evaluated"})
        second, _ = sentinel.write_reports([], scope="same", chapters="ch001", coverage={"status": "evaluated"})
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_file())
        self.assertFalse(json.loads(first.read_text(encoding="utf-8"))["safe_to_publish"])
        self.assertIn("generated", first.parts)

    def test_report_scope_cannot_escape_storage_directory(self):
        with self.assertRaises(ValueError):
            sentinel.write_reports([], scope="../outside", chapters=None)

    def test_green_report_is_not_a_publication_or_semantic_certificate(self):
        self.output("ch140", "ตุลาการเดินเข้ามา", "审判官走进来。")
        result = self.gate("ch140")
        payload = json.loads(result["json_path"].read_text(encoding="utf-8"))
        self.assertFalse(result["failed"])
        self.assertTrue(payload["checked_invariants_passed"])
        self.assertIsNone(payload["safe_to_publish"])
        self.assertIn("not proven", payload["semantic_fidelity"])


class ScanTests(unittest.TestCase):
    """Run single scans over the output and the reader copy, outside the staged gate."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, environment_without("NOVEL_SENTINEL_"), clear=True))
        self.sentinel = load_script("scripts/sentinel_quality_report.py")
        self.sentinel.WORKSPACE_ROOT = self.root
        self.sentinel.MOONREAD_ROOT = self.root / "MoonRead"

    def test_sentinel_quality_report_flags_known_glossary_leakage_fixture(self):
        """Sentinel catches approved glossary leakage and unusable Thai glossary terms."""
        novel_root = self.root / "Fixture Novel"
        glossary_root = novel_root / "01_Glossary"
        output_root = novel_root / "05_Output" / "ch001"
        reader_root = self.sentinel.MOONREAD_ROOT / "content/generated/books/fixture-novel/chapters"
        glossary_root.mkdir(parents=True)
        output_root.mkdir(parents=True)
        reader_root.mkdir(parents=True)
        (glossary_root / "Dreamwalker.md").write_text(
            "---\n"
            "original_term: Dreamwalker\n"
            "thai_term: ดรีมวอล์กเกอร์\n"
            "status: approved\n"
            "aliases: ['Dream Walker']\n"
            "---\n",
            encoding="utf-8",
        )
        (glossary_root / "Broken.md").write_text(
            "---\n"
            "original_term: Broken\n"
            "thai_term: ?????\n"
            "status: approved\n"
            "---\n",
            encoding="utf-8",
        )
        (glossary_root / "Pronoun Policy.md").write_text(
            "---\n"
            "type: novel-policy\n"
            "status: approved\n"
            "---\n"
            "# Pronoun policy\n",
            encoding="utf-8",
        )
        (output_root / "ch001.md").write_text("# ตอนที่ 1\n\nดรีมวอล์กเกอร์ (Dreamwalker)", encoding="utf-8")
        (reader_root / "ch001.md").write_text("# ตอนที่ 1\n\n**[Dream Walker]**", encoding="utf-8")
        registry = {"novels": [{"slug": "fixture-novel", "folder": "Fixture Novel", "output_dir": "05_Output"}]}

        findings = self.sentinel.scan_approved_glossary_leakage(registry, {"ch001"})

        self.assertTrue(any(f.category == "glossary_health" and f.severity == "blocker" for f in findings))
        self.assertTrue(any("Dreamwalker" in f.message and f.severity == "blocker" for f in findings))
        self.assertTrue(any(f.category == "approved_glossary_leakage" and f.severity == "blocker" for f in findings))
        self.assertFalse(any("Pronoun Policy.md" in f.path for f in findings))

    def test_sentinel_existing_guardrail_preserves_windows_path_for_registry_scope(self):
        """The whole path of an existing-guardrail issue survives, so the registry scope still matches it."""
        issue_path = self.root / "Sample Novel" / "05_Output" / "ch004" / "ch004.md"

        def append_registry_issue(novel: dict, issues: list[str], scoped: set[str]) -> None:
            if novel["slug"] == "sample-novel":
                issues.append(f"{issue_path}: forbidden output pattern")

        fake_guardrails = SimpleNamespace(check_selected_novel=append_registry_issue)
        self.sentinel.load_guardrail_module = lambda: fake_guardrails
        registry = {"novels": [{"slug": "sample-novel", "folder": "Sample Novel", "output_dir": "05_Output"}]}

        findings = self.sentinel.collect_existing_guardrails({"ch004"}, registry)
        filtered = self.sentinel.filter_findings_by_registry(findings, registry)

        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].path, str(issue_path))

    def test_sentinel_flags_glossary_note_leakage_without_flagging_story_ability_lists(self):
        """Sentinel catches leaked glossary category notes without blocking story/system lists."""
        output_root = self.root / "Fixture Novel" / "05_Output" / "ch001"
        output_root.mkdir(parents=True)
        (output_root / "ch001.md").write_text(
            "# ตอนที่ 1\n\n"
            "หยุดเวลา: ความสามารถที่ช่วยให้เธอหยุดโลกชั่วขณะ\n\n"
            "การร่ายเพลงสาป: ความสามารถ\n"
            "ดังซอริน: ชื่อตัวละคร\n",
            encoding="utf-8",
        )
        registry = {"novels": [{"slug": "fixture-novel", "folder": "Fixture Novel", "output_dir": "05_Output"}]}

        findings = self.sentinel.scan_glossary_note_leakage(registry, {"ch001"})

        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].category, "glossary_note_leakage")
        self.assertEqual(findings[0].severity, "blocker")
        self.assertIn("ชื่อตัวละคร", findings[0].evidence)

    def test_sentinel_glossary_coverage_flags_source_term_missing_in_output(self):
        """Libra coverage catches source glossary terms that disappear from translated output."""
        novel_root = self.root / "Fixture Novel"
        glossary_root = novel_root / "01_Glossary"
        source_root = novel_root / "03_Raw" / "ch164"
        output_root = novel_root / "05_Output" / "ch164"
        glossary_root.mkdir(parents=True)
        source_root.mkdir(parents=True)
        output_root.mkdir(parents=True)
        (glossary_root / "Kaelen Jacobs.md").write_text(
            "---\n"
            "original_term: Kaelen Jacobs\n"
            "thai_term: เคเลน เจคอบส์\n"
            "status: approved\n"
            "category: character\n"
            "aliases: ['Kaelen']\n"
            "---\n",
            encoding="utf-8",
        )
        (source_root / "source.json").write_text(
            json.dumps({"raw_text": "Kaelen looked at Kyle."}, ensure_ascii=False),
            encoding="utf-8",
        )
        (output_root / "ch164.md").write_text("# ตอนที่ 164\n\nไคลน์มองไคล์", encoding="utf-8")
        registry = {"novels": [
            {"slug": "fixture-novel", "folder": "Fixture Novel", "raw_dir": "03_Raw", "output_dir": "05_Output"}]}

        findings = self.sentinel.scan_glossary_source_coverage(registry, {"ch164"})

        self.assertTrue(any(
            f.category == "glossary_coverage_missing"
            and f.severity == "blocker"
            and "Kaelen -> เคเลน" in f.evidence
            and "near_miss=ไคลน์" in f.evidence
            for f in findings
        ))

    def test_sentinel_glossary_coverage_ignores_covered_subterm(self):
        """Libra coverage does not double-report a subterm when its longer approved term is rendered."""
        novel_root = self.root / "Fixture Novel"
        glossary_root = novel_root / "01_Glossary"
        source_root = novel_root / "03_Raw" / "ch001"
        output_root = novel_root / "05_Output" / "ch001"
        glossary_root.mkdir(parents=True)
        source_root.mkdir(parents=True)
        output_root.mkdir(parents=True)
        (glossary_root / "Conductor.md").write_text(
            "---\n"
            "original_term: Conductor\n"
            "thai_term: วาทยกร\n"
            "status: approved\n"
            "category: entity\n"
            "---\n",
            encoding="utf-8",
        )
        (glossary_root / "Conductor Quest.md").write_text(
            "---\n"
            "original_term: Conductor Quest\n"
            "thai_term: เควสต์คอนดักเตอร์\n"
            "status: approved\n"
            "category: system\n"
            "---\n",
            encoding="utf-8",
        )
        (source_root / "source.json").write_text(
            json.dumps({"raw_text": "The Conductor Quest is active."}, ensure_ascii=False),
            encoding="utf-8",
        )
        (output_root / "ch001.md").write_text("# ตอนที่ 1\n\nเควสต์คอนดักเตอร์เริ่มขึ้นแล้ว", encoding="utf-8")
        registry = {"novels": [
            {"slug": "fixture-novel", "folder": "Fixture Novel", "raw_dir": "03_Raw", "output_dir": "05_Output"}]}

        findings = self.sentinel.scan_glossary_source_coverage(registry, {"ch001"})

        self.assertFalse(findings)


if __name__ == "__main__":
    unittest.main()
