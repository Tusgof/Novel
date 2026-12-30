"""Compare the ported functions with the old engine's on the same inputs.

Remove this file together with the old engine.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from novel_engine import checks as new_checks
from novel_engine import config as new_config
from novel_engine import novel_rules as new_rules
from novel_engine import prompts as new_prompts
from novel_engine import source as new_source
from novel_engine import titles as new_titles
from novel_engine import types as new_types
from novel_engine.stages import format as new_format
from novel_engine.stages import helpers as new_helpers
from novel_engine.stages import qa as new_qa
from novel_engine.stages import refine as new_refine
from novel_engine.stages import translate as new_translate
from novel_pipeline import config as old_config
from novel_pipeline import lean as old_lean
from novel_pipeline import pipeline as old_pipeline
from novel_pipeline import prompts as old_prompts
from novel_pipeline import types as old_types
from novel_pipeline.stages import format as old_format
from novel_pipeline.stages import helpers as old_helpers
from novel_pipeline.stages import qa as old_qa
from novel_pipeline.stages import refine as old_refine
from novel_pipeline.stages import translate as old_translate
from tests.replay_fixture import write_glossary_term
from tests.support import ROOT


HGD, IRS, OHK, DSE = ("horror-game-developer", "infinite-regressor-stories",
                      "one-hit-kill-swordmaster", "deep-sea-embers")
MAPPED_TITLE, MAPPED_THAI = next(iter(old_pipeline.HGD_TITLE_MAP.items()))
STAGE_CONFIG = ROOT / "One Hit Kill Swordmaster/.system/config.yaml"


def attempt(function, root: Path | None = None):
    """Return ("ok", value) or ("error", type name, message), with the workspace path masked."""
    try:
        return "ok", function()
    except Exception as exc:  # the error itself is what gets compared
        return "error", type(exc).__name__, str(exc).replace(str(root), "<root>") if root else str(exc)


def write_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def title_outcome(resolve, types, novel_id, language, chapter_id, title, sidecar=None, glossary=None,
                  *, has_source=True, has_glossary_dir=True):
    """Resolve one title in a fresh workspace; return the outcome and the title.json left behind."""
    with tempfile.TemporaryDirectory() as temporary:
        workspace = types.WorkspacePaths.from_root(temporary)
        if not has_glossary_dir:
            workspace = SimpleNamespace(work=workspace.work)
        elif glossary is not None:
            workspace.glossary_dir.mkdir()
            write_glossary_term(workspace.glossary_dir, *glossary)
        config = SimpleNamespace(novel_id=novel_id, source_language="en", workspace=workspace)
        sidecar_path = workspace.work / chapter_id / "title.json"
        if sidecar is not None:
            write_file(sidecar_path, sidecar)
        source = types.ChapterSource(novel_id=novel_id, chapter_id=chapter_id, title=title,
                                     source_language=language) if has_source else None
        result = attempt(lambda: resolve(config, chapter_id, source))
        return result, sidecar_path.read_text(encoding="utf-8") if sidecar_path.exists() else None


def blocks_outcome(load, types, source_json, language):
    with tempfile.TemporaryDirectory() as temporary:
        workspace = types.WorkspacePaths.from_root(temporary)
        if source_json is not None:
            write_file(workspace.raw / "ch001/source.json", source_json)
        config = SimpleNamespace(novel_id="demo", source_language=language, workspace=workspace,
                                 chunking=types.ChunkingPolicy(1000, 400))

        def run():
            source, blocks = load(config, "ch001")
            return source.to_dict(), [block.to_dict() for block in blocks]

        return attempt(run, workspace.root)


class EquivalenceTests(unittest.TestCase):
    maxDiff = None

    def test_titles_match_the_old_engine(self):
        mapped = f"Chapter 1 - {MAPPED_TITLE}"
        clash = (MAPPED_TITLE, "คำอื่น")
        thai_sidecar = json.dumps({"thai_title": " บทที่ 1: การเสี่ยง "}, ensure_ascii=False)
        cases = [  # (inputs of title_outcome, text the outcome must contain, options)
            ((OHK, "en", "ch001", "Chapter 1: Taking Risks", thai_sidecar), "บทที่ 1: การเสี่ยง", {}),
            ((OHK, "en", "ch001", "Chapter 1: Taking Risks", "\ufeff" + thai_sidecar), "บทที่ 1: การเสี่ยง", {}),
            ((OHK, "en", "ch001", "Chapter 1: Risks", thai_sidecar, ("Risks", "อันตราย")), "violates approved glossary", {}),
            ((OHK, "en", "ch001", "Chapter 1: Risks", thai_sidecar, ("Risks", "การเสี่ยง")), "บทที่ 1: การเสี่ยง", {}),
            ((OHK, "en", "ch001", "", thai_sidecar), "บทที่ 1: การเสี่ยง", {}),
            ((OHK, "en", "ch002", "Chapter 2: No Sidecar"), "Missing Thai title sidecar", {}),
            ((OHK, "en", "ch002", "Chapter 2: Broken", "{"), "Missing Thai title sidecar", {}),
            ((OHK, "en", "ch002", "Chapter 2: A List", "[]"), "Missing Thai title sidecar", {}),
            ((OHK, "en", "ch002", "Chapter 2: Blank", '{"thai_title": " "}'), "Missing Thai title sidecar", {}),
            ((OHK, "en", "ch002", "Chapter 2: Number", '{"thai_title": 2}'), "Missing Thai title sidecar", {}),
            ((OHK, "", "ch002", "Chapter 2: Config Language"), "Missing Thai title sidecar", {}),
            ((OHK, "en", "ch002", "2"), "2", {}),
            ((HGD, "en", "ch001", mapped), f"ตอนที่ 1 - {MAPPED_THAI}", {}),
            ((HGD, "en", "ch001", f"\ufeff# {mapped} [2]"), f"ตอนที่ 1 - {MAPPED_THAI} [2]", {}),
            ((HGD, "en", "ch001", mapped, None, clash), "violates approved glossary", {}),
            ((HGD, "en", "extra", mapped), "Missing HGD Thai title mapping", {}),
            ((HGD, "en", "ch002", "Chapter 2 - Not In The Map"), "Missing HGD Thai title mapping", {}),
            ((HGD, "en", "ch003", "Prologue"), "Prologue", {}),
            ((HGD, "en", "ch003", ""), "บทที่ 3", {}),
            ((IRS, "en", "ch003", "Chapter 3 - Something"), "Missing IRS Thai title sidecar", {}),
            ((IRS, "en", "ch003", "Epilogue"), "Missing Thai title sidecar", {}),
            ((DSE, "zh", "ch004", "第四章 名字"), "Missing translated chapter title sidecar", {}),
            ((DSE, "zh", "ch004", "Chapter 4"), "Chapter 4", {}),
            ((DSE, "zh", "ch004", "Chapter 4 Harbor", None, ("Harbor", "ท่าเรือ")), "violates approved glossary", {}),
            ((DSE, "zh", "ch004", "Chapter 4 Harbor", None, ("Tower", "หอคอย")), "Chapter 4 Harbor", {}),
            ((DSE, "zh", "ch004", "Chapter 4", None, None), "Chapter 4", {"has_glossary_dir": False}),
            ((DSE, "zh", "ch006", ""), "บทที่ 6", {}),
            ((DSE, "zh", "ch006", "", None, None), "บทที่ 6", {"has_source": False}),
            ((DSE, "zh", "extra", ""), "extra", {}),
            ((DSE, "zh", "ch009", "序章"), "บทที่ 9", {}),
        ]
        # Chinese numerals, then the forms that cannot be read and fall back to the chapter id (9).
        for raw, number in (("五", 5), ("12", 12), ("十", 10), ("十五", 15), ("二十", 20), ("二十三", 23),
                            ("百", 100), ("两百", 200), ("一百零五", 105), ("三百二十一", 321), ("一〇二", 102),
                            ("千百", 9), ("千十", 9), ("十千", 9), ("一千", 9), ("零", 9)):
            cases.append(((DSE, "zh", "ch009", f"第{raw}章"), f"บทที่ {number}", {}))
        for inputs, expected, options in cases:
            with self.subTest(inputs=inputs, **options):
                new = title_outcome(new_titles.resolve_chapter_output_title, new_types, *inputs, **options)
                old = title_outcome(old_pipeline._resolve_chapter_output_title, old_types, *inputs, **options)
                self.assertEqual(new, old)
                result = new[0]
                if result[0] == "ok":
                    self.assertEqual(result[1], expected)
                else:
                    self.assertIn(expected, result[2])

    def test_hgd_title_rules_match_the_old_engine(self):
        self.assertEqual(new_rules.HGD_TITLE_MAP, old_pipeline.HGD_TITLE_MAP)
        self.assertEqual(new_rules.HGD_TITLE_RE, old_pipeline.HGD_TITLE_RE)
        titles = [f"Chapter 7 - {title}" for title in old_pipeline.HGD_TITLE_MAP]
        for title in (*titles, "ตอนที่ 7 - Exit", "Chapter 7 - Exit [2]", "chapter 7 - exit", "Chapter 7 - Unknown", "Exit", ""):
            with self.subTest(title=title):
                for chapter_id in ("ch007", "extra"):
                    self.assertEqual(new_rules.normalize_hgd_chapter_title(chapter_id, title),
                                     old_pipeline._normalize_hgd_chapter_title(chapter_id, title))
                self.assertEqual(new_rules.looks_like_hgd_english_title(title),
                                 old_pipeline._looks_like_hgd_english_title(title))
                self.assertEqual(new_rules.looks_like_irs_english_title(title),
                                 old_pipeline._looks_like_irs_english_title(title))

    def test_format_checks_match_the_old_engine(self):
        for text, source, expected in (
            ("ปกติ", None, 0), ("มี 漢 ปน", None, 1), ('"\nบรรทัด', None, 1), ("“\nบรรทัด\n”", None, 2),
            ("provider quota", None, 2), ("ก ข", "ก  ข", 0), ("ก ข ค", "ก ข", 1), ("ก ข", "...", 0),
            *((marker.upper(), None, 1) for marker in old_pipeline._FORMATTING_PROVIDER_META_MARKERS),
        ):
            with self.subTest(text=text, source=source):
                new = new_checks.validate_formatted_text(text, source)
                self.assertEqual(new, old_pipeline.validate_formatted_text(text, source))
                self.assertEqual(len(new), expected)

    def test_annotation_repairs_match_the_old_engine(self):
        for text, expected in (
            ("คำ [漢字] ต่อ", ["square_bracket_cjk"]), ("คำ【漢字】ต่อ", ["square_bracket_cjk"]),
            ("คำ（漢字）ต่อ", ["paren_cjk"]), ("คำ (漢字) และ (字) ต่อ", ["paren_cjk"]),
            ("คำ《書名》ต่อ", ["book_title_cjk"]),
            ("ก [漢] ข (漢) ค《漢》", ["square_bracket_cjk", "paren_cjk", "book_title_cjk"]),
            ("ไม่มีอะไร", []), ("คำ [English] ต่อ", []), ("", []),
        ):
            with self.subTest(text=text):
                new = new_checks.apply_source_script_annotation_repairs(text)
                self.assertEqual(new, old_pipeline._apply_source_script_annotation_repairs(text))
                self.assertEqual([repair["type"] for repair in new[1]], expected)

    def test_blocks_match_the_old_engine(self):
        chinese = "\n\n".join("船长走进了雾中的甲板，看见远处的灯火。" * 15 for _ in range(10))
        english = "\n\n".join("The keeper walked along the harbor wall at night. " * 10 for _ in range(17))
        self.assertGreaterEqual(len(chinese), 2800)
        self.assertGreaterEqual(len(english.split()), 1500)

        def source_json(text, **extra):
            return json.dumps({"raw_text": text, **extra}, ensure_ascii=False)

        full = {"novel_id": "other", "chapter_id": "ch009", "title": "T", "source_language": "ko"}
        for name, text, language, expected in (
            ("chinese", source_json(chinese, **full), "zh", 4), ("english", source_json(english, **full), "en", 5),
            ("one long paragraph", source_json("船" * 2500), "zh", 3), ("defaults", source_json("One line."), "en", 1),
            ("no text", "{}", "en", 0), ("missing", None, "en", "ValueError"), ("invalid", "{", "en", "JSONDecodeError"),
        ):
            with self.subTest(name):
                new = blocks_outcome(new_source.load_chapter_source_and_blocks, new_types, text, language)
                old = blocks_outcome(old_pipeline._load_chapter_source_and_blocks, old_types, text, language)
                self.assertEqual(new, old)
                self.assertEqual(len(new[1][1]) if new[0] == "ok" else new[1], expected)

    def test_tdu_repairs_match_the_old_engine(self):
        self.assertEqual(new_rules._TDU_REPAIR_RULES, old_lean._TDU_REPAIR_RULES)
        self.assertEqual(new_rules._TDU_CHAPTER_REPAIR_RULES, old_lean._TDU_CHAPTER_REPAIR_RULES)
        tdu = "ten-day-ultimatum"
        sources = [source for source, _ in old_lean._TDU_REPAIR_RULES]
        cases = [(source, tdu, "ch001") for source in sources]
        for chapter_id, rules in old_lean._TDU_CHAPTER_REPAIR_RULES.items():
            for source, _ in rules:
                cases += [(source, tdu, chapter_id), (source, tdu, "ch001")]
        cases += [(" ".join(sources * 2), tdu, "ch013"), (" ".join(sources), OHK, "ch013"), ("ปกติ", tdu, "ch012")]
        for text, novel_id, chapter_id in cases:
            with self.subTest(text=text[:40], novel_id=novel_id, chapter_id=chapter_id):
                options = {"novel_id": novel_id, "chapter_id": chapter_id}
                self.assertEqual(new_rules.apply_tdu_repairs(text, **options),
                                 old_lean._apply_tdu_repairs(text, **options))
        self.assertEqual(new_rules.apply_tdu_repairs(sources[0], novel_id=tdu),
                         old_lean._apply_tdu_repairs(sources[0], novel_id=tdu))
        self.assertTrue(new_rules.apply_tdu_repairs(sources[0], novel_id=tdu)[1])

    def test_formatting_matches_the_old_engine(self):
        sentences = " ".join(f"ประโยคที่ {i} ยาวพอสมควร." for i in range(60))
        for text in ("สั้น", sentences, sentences.replace(".", ""), "ก" * 900, 'คำ "ป้าย" ต่อ\n\n"\nเนื้อหา\n"',
                     'เขาพูดว่า "สวัสดี"', '"ไปก่อน" เธอกล่าว', '"' + "ยาว" * 20 + '"', "ปัง!", '"ปัง!"', ""):
            with self.subTest(text=text[:40]):
                self.assertEqual(new_format.split_long_paragraphs(text, max_len=120),
                                 old_format._split_long_paragraphs(text, max_len=120))
                self.assertEqual(new_format.split_long_paragraphs(text), old_format._split_long_paragraphs(text))
                self.assertEqual(new_format.format_block_text(text), old_format.format_block_text(text))
                self.assertEqual(new_format.cleanup_provider_formatted_text(text),
                                 old_format.cleanup_provider_formatted_text(text))

    def test_stages_match_the_old_engine(self):
        """Each stage must ask the same question and treat the same answer the same way."""
        thai = "คนเฝ้าประภาคารเดินไปตามกำแพงท่าเรือ"
        long_source = "The keeper walked along the harbor wall. " * 20
        image = "https://example.com/map.png"
        cases = [  # (stage, source, literal, refined, provider answer, expected result)
            ("literal", "One. Two.", "", "", f"{thai}\n{thai}", "ok"),
            ("literal", "One. Two.", "", "", thai, "ok"),
            ("literal", image, "", "", "แผนที่.png", "ok"),
            ("literal", image, "", "", "ก long-latin-file-name.png", "ok"),
            ("literal", image, "", "", "map.png", "did not return parseable Thai"),
            ("literal", "One.", "", "", "no Thai here", "did not return parseable Thai"),
            ("literal", long_source, "", "", thai, "truncated literal output"),
            ("literal", "One.", "", "", "ก " + "漢" * 30, "mojibake"),
            ("literal", "One.", "", "", "", "empty_stdout"),
            ("refine", "One.", thai, "", f"# หัว\n{thai}\n\nมี Craft notes ในบรรทัด\n{thai}\n**Craft notes\nx", "ok"),
            ("refine", "One.", thai * 10, "", thai, "ok"),
            ("refine", "One.", thai, "", "English only answer", "returned mojibake"),
            ("refine", "One.", "English only literal", "", thai, "Fallback literal draft"),
            ("refine", "One.", thai, "", "", "empty_stdout"),
            ("qa", "One.", thai, thai, "PASS: fine", "ok"),
            ("qa", "One.", thai, thai, "FAIL: meaning changed\n\nPlease fix it.", "ok"),
            ("qa", "One.", f"{thai}\n" * 4, thai, "PASS: fine", "ok"),
            ("qa", "One.", thai, "English only answer", "unused", "ok"),
            ("qa", "One.", thai, "You hit your limit", "unused", "ok"),
            ("qa", "One.", thai, "request failed", "unused", "ok"),
            ("qa", "One.", thai, "ผู้ดูแลเดินไปตามกำแพงท่าเรือ", "unused", "ok"),
            ("qa", "One.", thai, "", "unused", "ok"),
            ("qa", "One.", thai, "สำนัก [...] 漢", "unused", "ok"),
            ("qa", "One.", thai, thai, "No Thai translation was provided.", "incorrectly reported"),
            ("qa", "One.", thai, thai, "", "empty_stdout"),
        ]
        engines = (
            (new_types, new_config, new_prompts, new_translate, new_refine, new_qa),
            (old_types, old_config, old_prompts, old_translate, old_refine, old_qa),
        )
        for case in cases:
            with self.subTest(case=[str(part)[:40] for part in case]):
                new, old = (self._stage_outcome(engine, *case[:-1]) for engine in engines)
                self.assertEqual(new, old)
                self.assertEqual(new[0][0], "ok" if case[-1] == "ok" else "error")
                if case[-1] != "ok":
                    self.assertIn(case[-1], new[0][2])

    def test_stage_helpers_match_the_old_engine(self):
        for source, answer in (
            ("", "ไทย"), ("One. Two.", "หนึ่ง. สอง."), ("One. Two.", "One => หนึ่ง\nTwo => สอง"), ("一。 二。", "一 => หนึ่ง\n二 => สอง"),
            ("一。 二。", "1: หนึ่ง\n[2]: สอง"), ("一。 二。", "一。: หนึ่ง\nเขาว่า: สอง"),
            ("一。 二。", "หนึ่ง\n\n- รายการ\nสอง with English\nสอง"), ("一。 二。", "English"),
        ):
            with self.subTest(source=source, answer=answer):
                new = new_translate.parse_literal_pairs(source, answer)
                self.assertEqual([pair.to_dict() for pair in new],
                                 [pair.to_dict() for pair in old_translate.parse_literal_pairs(source, answer)])
        self.assertEqual(new_refine._clean_refined_output(" "), old_refine._clean_refined_output(" "))

        def formatted(types, helpers):
            pair = types.LiteralSentencePair("One.", "หนึ่ง")
            entries = [types.GlossaryEntry(original_term="b", thai_term="ข", category=""),
                       types.GlossaryEntry(original_term="a", thai_term="ก", category="c", rejected_variants=("ค", "ง"))]
            return (helpers.format_glossary_subset([]), helpers.format_glossary_subset(entries),
                    *(helpers.format_literal_draft(types.LiteralDraft(
                        block_id="b", chapter_id="ch001", source_text="One.", sentence_pairs=pairs))
                      for pairs in ((), (pair, pair))))

        self.assertEqual(formatted(new_types, new_helpers), formatted(old_types, old_helpers))

    def _stage_outcome(self, engine, stage, source, literal, refined, answer):
        types, config_module, prompts, translate, refine, qa = engine
        requests = []

        def answer_request(request):
            requests.append(request.to_dict())
            return types.ProviderResponse(provider="demo", command=(), stdout=answer, model=request.model)

        config = config_module.load_app_config(STAGE_CONFIG)
        draft = types.LiteralDraft(block_id="b", chapter_id="ch001", source_text=source,
                                   sentence_pairs=tuple(types.LiteralSentencePair(source, line)
                                                        for line in literal.splitlines()))
        common = {
            "config": config,
            "block": types.TextBlock(block_id="b", chapter_id="ch001", source_text=source, source_language="en"),
            "glossary_subset": [types.GlossaryEntry(original_term="keeper", thai_term="คนเฝ้า", category="role",
                                                    rejected_variants=("ผู้ดูแล",)),
                                types.GlossaryEntry(original_term="wall", thai_term="", category="")],
            "provider_runner": SimpleNamespace(spec=SimpleNamespace(name="demo"), run_with_retry=answer_request),
            "model": "m",
            "prompt_store": prompts.PromptStore(ROOT / "prompts/lean"),
        }
        if stage == "literal":
            call = lambda: translate.run_literal_translation_stage(**common)
        elif stage == "refine":
            call = lambda: refine.run_refine_stage(
                **common, literal_draft=draft, style_profile_key=config.default_style_profile, output_title="ชื่อ")
        else:
            call = lambda: qa.run_qa_stage(
                **common, literal_draft=draft,
                refined_draft=types.RefinedDraft(block_id="b", chapter_id="ch001", refined_text=refined))
        result = attempt(lambda: call().to_dict())
        return result, requests


if __name__ == "__main__":
    unittest.main()
