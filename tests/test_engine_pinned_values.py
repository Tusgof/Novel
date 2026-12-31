"""Compare the ported functions with what the old engine gave for the same inputs.

The old engine's results are in golden/old_engine_values.json; support.pinned reads them.
"""

from __future__ import annotations

import argparse
import ast
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from novel_engine import checks as new_checks
from novel_engine import config as new_config
from novel_engine import novel_rules as new_rules
from novel_engine import paths
from novel_engine import prompts as new_prompts
from novel_engine import source as new_source
from novel_engine import titles as new_titles
from novel_engine import types as new_types
from novel_engine.providers import base as new_base
from novel_engine.run import batch as new_batch
from novel_engine.run import chapter as new_chapter
from novel_engine.run import checkpoints as new_cp
from novel_engine.run import gate as new_gate
from novel_engine.run import glossary_terms as new_terms
from novel_engine.run import routes as new_routes
from novel_engine.stages import format as new_format
from novel_engine.stages import helpers as new_helpers
from novel_engine.stages import qa as new_qa
from novel_engine.stages import refine as new_refine
from novel_engine.stages import translate as new_translate
from tests.replay_fixture import NOVEL_FOLDER, write_fixture_novel, write_glossary_term
from tests.support import (
    PINNED_VALUES, PinnedTestCase, ROOT, option_table, pinned, setting_masks,
)


HGD, IRS, OHK, DSE = ("horror-game-developer", "infinite-regressor-stories",
                      "one-hit-kill-swordmaster", "deep-sea-embers")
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


def title_outcome(novel_id, language, chapter_id, title, sidecar=None, glossary=None,
                  *, has_source=True, has_glossary_dir=True):
    """Resolve one title in a fresh workspace; return the outcome and the title.json left behind."""
    with tempfile.TemporaryDirectory() as temporary:
        workspace = new_types.WorkspacePaths.from_root(temporary)
        if not has_glossary_dir:
            workspace = SimpleNamespace(work=workspace.work)
        elif glossary is not None:
            workspace.glossary_dir.mkdir()
            write_glossary_term(workspace.glossary_dir, *glossary)
        config = SimpleNamespace(novel_id=novel_id, source_language="en", workspace=workspace)
        sidecar_path = workspace.work / chapter_id / "title.json"
        if sidecar is not None:
            write_file(sidecar_path, sidecar)
        source = new_types.ChapterSource(novel_id=novel_id, chapter_id=chapter_id, title=title,
                                         source_language=language) if has_source else None
        result = attempt(lambda: new_titles.resolve_chapter_output_title(config, chapter_id, source))
        return result, sidecar_path.read_text(encoding="utf-8") if sidecar_path.exists() else None


def command_outcome(main, options):
    """Return what a command line ended with, printed and complained about."""
    stdout, stderr = io.StringIO(), io.StringIO()
    with patch.dict(os.environ, PYTHON_COLORS="0", COLUMNS="80"), redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = main(options)
        except (Exception, SystemExit) as exc:
            code = f"{type(exc).__name__}: {exc}"
    return code, stdout.getvalue(), stderr.getvalue()


def without_usage(text: str) -> str:
    """Return argparse's own message only: its usage and help are laid out differently in each Python version."""
    if not text.startswith("usage: "):
        return text
    return text[text.index("error: "):] if "error: " in text else "<HELP>"


def lean_parser(main) -> argparse.ArgumentParser:
    """Return the parser that main builds, stopping before it is used."""
    with patch.object(argparse.ArgumentParser, "parse_args", autospec=True, side_effect=InterruptedError) as parse:
        try:
            main([])
        except InterruptedError:
            return parse.call_args.args[0]
    raise AssertionError("main did not parse its options")


def blocks_outcome(source_json, language):
    with tempfile.TemporaryDirectory() as temporary:
        workspace = new_types.WorkspacePaths.from_root(temporary)
        if source_json is not None:
            write_file(workspace.raw / "ch001/source.json", source_json)
        config = SimpleNamespace(novel_id="demo", source_language=language, workspace=workspace,
                                 chunking=new_types.ChunkingPolicy(1000, 400))

        def run():
            source, blocks = new_source.load_chapter_source_and_blocks(config, "ch001")
            return source.to_dict(), [block.to_dict() for block in blocks]

        return attempt(run, workspace.root)


class PinnedValuesTests(unittest.TestCase):
    def test_unknown_test_id_is_an_error(self):
        with self.assertRaises(KeyError):
            pinned("test_engine_pinned_values::no_such_test")

    def test_every_stored_test_id_names_an_existing_test(self):
        stored = json.loads(PINNED_VALUES.read_text(encoding="utf-8"))
        self.assertTrue(stored)
        for test_id in stored:
            with self.subTest(test_id):
                file_name, test_name = test_id.split("::")
                tree = ast.parse((ROOT / "tests" / f"{file_name}.py").read_text(encoding="utf-8"))
                self.assertIn(test_name, [item.name for node in tree.body if isinstance(node, ast.ClassDef)
                                          for item in node.body if isinstance(item, ast.FunctionDef)])


class PortedFunctionTests(PinnedTestCase):
    def test_titles_match_the_old_engine(self):
        mapped_title, mapped_thai = next(iter(new_rules.HGD_TITLE_MAP.items()))
        mapped = f"Chapter 1 - {mapped_title}"
        clash = (mapped_title, "คำอื่น")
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
            ((HGD, "en", "ch001", mapped), f"ตอนที่ 1 - {mapped_thai}", {}),
            ((HGD, "en", "ch001", f"\ufeff# {mapped} [2]"), f"ตอนที่ 1 - {mapped_thai} [2]", {}),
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
        outcomes = []
        for inputs, expected, options in cases:
            with self.subTest(inputs=inputs, **options):
                result, sidecar = title_outcome(*inputs, **options)
                outcomes.append((json.dumps([inputs, options], ensure_ascii=False), {"result": result, "sidecar": sidecar}))
                if result[0] == "ok":
                    self.assertEqual(result[1], expected)
                else:
                    self.assertIn(expected, result[2])
        self.assert_pinned(outcomes)

    def test_missing_title_errors_name_a_command_that_exists(self):
        for inputs in ((OHK, "en", "ch002", "Chapter 2: No Sidecar"), (DSE, "zh", "ch004", "第四章 名字")):
            with self.subTest(inputs=inputs):
                (_, error, message), _ = title_outcome(*inputs)
                self.assertEqual(error, "RuntimeError")
                self.assertIn("Run the translate-titles command for this range", message)
                self.assertNotIn("translate_chapter_titles.py", message)

    def test_hgd_title_rules_match_the_old_engine(self):
        cases = [("map", new_rules.HGD_TITLE_MAP),
                 ("pattern", [new_rules.HGD_TITLE_RE.pattern, new_rules.HGD_TITLE_RE.flags])]
        titles = [f"Chapter 7 - {title}" for title in new_rules.HGD_TITLE_MAP]
        for title in (*titles, "ตอนที่ 7 - Exit", "Chapter 7 - Exit [2]", "chapter 7 - exit", "Chapter 7 - Unknown", "Exit", ""):
            cases.append((f"title: {title}", {
                **{chapter_id: new_rules.normalize_hgd_chapter_title(chapter_id, title) for chapter_id in ("ch007", "extra")},
                "looks like hgd": new_rules.looks_like_hgd_english_title(title),
                "looks like irs": new_rules.looks_like_irs_english_title(title)}))
        self.assert_pinned(cases)

    def test_format_checks_match_the_old_engine(self):
        markers = new_checks._FORMATTING_PROVIDER_META_MARKERS
        cases = [("markers", markers)]
        for text, source, expected in (
            ("ปกติ", None, 0), ("มี 漢 ปน", None, 1), ('"\nบรรทัด', None, 1), ("“\nบรรทัด\n”", None, 2),
            ("provider quota", None, 2), ("ก ข", "ก  ข", 0), ("ก ข ค", "ก ข", 1), ("ก ข", "...", 0),
            *((marker.upper(), None, 1) for marker in markers),
        ):
            with self.subTest(text=text, source=source):
                found = new_checks.validate_formatted_text(text, source)
                cases.append((f"{text} | {source}", found))
                self.assertEqual(len(found), expected)
        self.assert_pinned(cases)

    def test_annotation_repairs_match_the_old_engine(self):
        cases = []
        for text, expected in (
            ("คำ [漢字] ต่อ", ["square_bracket_cjk"]), ("คำ【漢字】ต่อ", ["square_bracket_cjk"]),
            ("คำ（漢字）ต่อ", ["paren_cjk"]), ("คำ (漢字) และ (字) ต่อ", ["paren_cjk"]),
            ("คำ《書名》ต่อ", ["book_title_cjk"]),
            ("ก [漢] ข (漢) ค《漢》", ["square_bracket_cjk", "paren_cjk", "book_title_cjk"]),
            ("ไม่มีอะไร", []), ("คำ [English] ต่อ", []), ("", []),
        ):
            with self.subTest(text=text):
                repaired = new_checks.apply_source_script_annotation_repairs(text)
                cases.append((text, repaired))
                self.assertEqual([repair["type"] for repair in repaired[1]], expected)
        self.assert_pinned(cases)

    def test_blocks_match_the_old_engine(self):
        chinese = "\n\n".join("船长走进了雾中的甲板，看见远处的灯火。" * 16 for _ in range(10))
        english = "\n\n".join("The keeper walked along the harbor wall at night. " * 10 for _ in range(17))
        self.assertGreaterEqual(len(chinese), 3000)
        self.assertGreaterEqual(len(english.split()), 1500)

        def source_json(text, **extra):
            return json.dumps({"raw_text": text, **extra}, ensure_ascii=False)

        full = {"novel_id": "other", "chapter_id": "ch009", "title": "T", "source_language": "ko"}
        cases = []
        for name, text, language, expected in (
            ("chinese", source_json(chinese, **full), "zh", 4), ("english", source_json(english, **full), "en", 5),
            ("one long paragraph", source_json("船" * 2500), "zh", 3), ("defaults", source_json("One line."), "en", 1),
            ("no text", "{}", "en", 0), ("missing", None, "en", "ValueError"), ("invalid", "{", "en", "JSONDecodeError"),
        ):
            with self.subTest(name):
                outcome = blocks_outcome(text, language)
                cases.append((name, outcome))
                self.assertEqual(len(outcome[1][1]) if outcome[0] == "ok" else outcome[1], expected)
        self.assert_pinned(cases)

    def test_tdu_repairs_match_the_old_engine(self):
        tdu = "ten-day-ultimatum"
        sources = [source for source, _ in new_rules._TDU_REPAIR_RULES]
        inputs = [(source, tdu, "ch001") for source in sources]
        for chapter_id, rules in new_rules._TDU_CHAPTER_REPAIR_RULES.items():
            for source, _ in rules:
                inputs += [(source, tdu, chapter_id), (source, tdu, "ch001")]
        inputs += [(" ".join(sources * 2), tdu, "ch013"), (" ".join(sources), OHK, "ch013"), ("ปกติ", tdu, "ch012")]
        cases = [("rules", new_rules._TDU_REPAIR_RULES), ("chapter rules", new_rules._TDU_CHAPTER_REPAIR_RULES)]
        for number, (text, novel_id, chapter_id) in enumerate(inputs):
            cases.append((f"{number:02} {novel_id} {chapter_id}: {text[:40]}",
                          new_rules.apply_tdu_repairs(text, novel_id=novel_id, chapter_id=chapter_id)))
        without_chapter = new_rules.apply_tdu_repairs(sources[0], novel_id=tdu)
        self.assertTrue(without_chapter[1])
        self.assert_pinned([*cases, ("no chapter id", without_chapter)])

    def test_formatting_matches_the_old_engine(self):
        sentences = " ".join(f"ประโยคที่ {i} ยาวพอสมควร." for i in range(60))
        self.assert_pinned((f"{number:02} {text[:40]}", {
            "split at 120": new_format.split_long_paragraphs(text, max_len=120),
            "split": new_format.split_long_paragraphs(text),
            "formatted": new_format.format_block_text(text),
            "cleaned": new_format.cleanup_provider_formatted_text(text),
        }) for number, text in enumerate((
            "สั้น", sentences, sentences.replace(".", ""), "ก" * 900, 'คำ "ป้าย" ต่อ\n\n"\nเนื้อหา\n"',
            'เขาพูดว่า "สวัสดี"', '"ไปก่อน" เธอกล่าว', '"' + "ยาว" * 20 + '"', "ปัง!", '"ปัง!"', "")))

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
        config = new_config.load_app_config(STAGE_CONFIG)
        outcomes = []
        for number, case in enumerate(cases):
            with self.subTest(case=[str(part)[:40] for part in case]):
                result, requests = self._stage_outcome(config, *case[:-1])
                outcomes.append((f"{number:02} {case[0]}: {case[-2][:40]}", {"result": result, "requests": requests}))
                self.assertEqual(result[0], "ok" if case[-1] == "ok" else "error")
                if case[-1] != "ok":
                    self.assertIn(case[-1], result[2])
        self.assert_pinned(outcomes, setting_masks(config))

    def test_stage_helpers_match_the_old_engine(self):
        cases = [(f"pairs: {source} | {answer}",
                  [pair.to_dict() for pair in new_translate.parse_literal_pairs(source, answer)])
                 for source, answer in (
                     ("", "ไทย"), ("One. Two.", "หนึ่ง. สอง."), ("One. Two.", "One => หนึ่ง\nTwo => สอง"),
                     ("一。 二。", "一 => หนึ่ง\n二 => สอง"), ("一。 二。", "1: หนึ่ง\n[2]: สอง"),
                     ("一。 二。", "一。: หนึ่ง\nเขาว่า: สอง"), ("一。 二。", "หนึ่ง\n\n- รายการ\nสอง with English\nสอง"),
                     ("一。 二。", "English"))]
        pair = new_types.LiteralSentencePair("One.", "หนึ่ง")
        entries = [new_types.GlossaryEntry(original_term="b", thai_term="ข", category=""),
                   new_types.GlossaryEntry(original_term="a", thai_term="ก", category="c", rejected_variants=("ค", "ง"))]
        self.assert_pinned([
            *cases,
            ("blank refined output", new_refine._clean_refined_output(" ")),
            ("no glossary", new_helpers.format_glossary_subset([])),
            ("glossary", new_helpers.format_glossary_subset(entries)),
            *((f"literal draft of {len(pairs)}", new_helpers.format_literal_draft(new_types.LiteralDraft(
                block_id="b", chapter_id="ch001", source_text="One.", sentence_pairs=pairs)))
              for pairs in ((), (pair, pair))),
        ])

    def test_glossary_projection_matches_the_old_engine(self):
        entries = [new_types.GlossaryEntry(original_term=term, thai_term=thai, category="term", status=status, aliases=aliases)
                   for term, thai, status, aliases in (
                       ("Gate", "ประตู", "approved", ()), ("Black Gate", "ประตูดำ", "Approved", ("Dark Gate",)),
                       ("审判官", "ตุลาการ", "approved", ()), ("tower", "หอคอย", "proposed", ()))]
        cases = []
        for source, terms in (
            ("The Black Gate stood by the Gate and the tower.", ["ประตูดำ", "ประตู"]),
            ("Gates and Gateway, but one Dark Gate.", ["ประตูดำ"]),
            ("审判官走进来。审判官坐下。", ["ตุลาการ"]),
            ("Nothing here.", []),
        ):
            with self.subTest(source=source):
                block = new_types.TextBlock(block_id="b", chapter_id="ch001", source_text=source, source_language="en")
                chosen = new_terms.chapter_glossary_subset(block, {entry.original_term: entry for entry in entries})
                projected = new_terms.project_glossary_terms(source, entries)
                cases.append((source, {"chosen": [entry.to_dict() for entry in chosen],
                                       "projected from chosen": new_terms.project_glossary_terms(source, chosen),
                                       "projected from all": projected}))
                self.assertEqual([item["thai_term"] for item in projected[1]], terms)
        self.assert_pinned(cases)

    def test_candidate_review_and_promotion_match_the_old_engine(self):
        source = "Lantern, river, Chapter, bridge and x met at the Tower of Dawn."
        final = "โคม ตะเกียง แม่น้ำ บทที่ สะพาน เอ็กซ์ river หอคอย"
        rows = (("Lantern", "โคม", "high"), ("Lantern", "ตะเกียง", "high"), ("river", "แม่น้ำ", "High"),
                ("river", "river", "high"), ("Chapter", "บทที่", "high"), ("bridge", "สะพาน", "low"), ("x", "เอ็กซ์", "high"),
                ("absent", "โคม", "high"), ("Tower of", "หาย", "high"), ("Tower", "หอคอย", "high"), ("Dawn", "โคม", "high"))
        candidates = [{"original_term": original, "observed_thai": thai, "confidence": confidence, "chapter_id": "ch001"}
                      for original, thai, confidence in rows]

        glossary = {term: new_types.GlossaryEntry(original_term=term, thai_term=thai, category="term")
                    for term, thai in (("Tower", "ป้อม"), ("Dawn", "โคม"))}
        reviewed = new_terms.review_proposed_candidates(candidates=candidates, source_text=source, final_text=final)
        # Promote the unreviewed list as well: the review removes conflicts that promotion also handles.
        promotions = []
        for accepted in (reviewed["accepted"], candidates):
            promoted, decisions = new_terms.promote_reviewed_candidates(review={"accepted": accepted}, glossary=dict(glossary))
            promotions.append(([entry.to_dict() for entry in promoted], decisions))
        self.assert_pinned([("reviewed", reviewed), ("promoted after review", promotions[0]),
                            ("promoted without review", promotions[1])])
        self.assertEqual(len({item["review_reason"] for item in reviewed["rejected"]}), 6)
        self.assertIn("river", [entry["original_term"] for entry in promotions[0][0]])
        self.assertEqual({item.get("promotion_reason") for item in promotions[1][1]}, {
            None, "confidence_not_high", "conflicting_candidate_mapping", "conflicts_with_existing_glossary",
            "already_in_experiment_glossary"})

    def test_checkpoint_hashes_match_the_old_engine(self):
        options = {"stage": "refinement", "source_hash": "a", "glossary_hash": "b", "prompt_hash": "c"}
        entry = new_types.GlossaryEntry(original_term="Gate", thai_term="ประตู", category="term")
        self.assert_pinned([
            ("with dependencies", new_cp.checkpoint_input_hash(**options, dependencies={"x": "y"})),
            ("without dependencies", new_cp.checkpoint_input_hash(**options)),
            ("glossary", new_cp.glossary_digest({"Gate": entry})),
        ])

    def test_prompt_digest_follows_every_prompt_and_settings_file(self):
        # The digest covers a novel's own settings, so its value is not pinned.
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        write_fixture_novel(root)
        novel_root = root / NOVEL_FOLDER
        settings = novel_root / STAGE_CONFIG.parent.name
        config = new_config.load_app_config(settings / STAGE_CONFIG.name)
        with patch.object(paths, "CODE_ROOT", root):
            digests = [new_cp.pipeline_prompt_digest(config)]
            self.assertEqual(new_cp.pipeline_prompt_digest(config), digests[0])
            for path in (*(root / "prompts/lean" / f"{name}.md"
                           for name in ("literal_translation", "refinement", "qa_judge", "term_harvest")),
                         *(settings / name for name in ("lean_voice.md", "providers.yaml", "config.yaml", "style_profiles.yaml")),
                         novel_root / "RESEARCH_PROFILE.yaml"):  # the fixture has none, so this one appears
                with path.open("a", encoding="utf-8") as file:
                    file.write("\n# changed\n")
                digests.append(new_cp.pipeline_prompt_digest(config))
        self.assertEqual(len(set(digests)), 10)

    def test_long_paragraph_split_matches_the_old_engine(self):
        lines = [f"บรรทัดที่ {index} " + "ก" * 180 for index in range(6)]
        self.assert_pinned((f"{number} {text[:40]}", {
            "default": new_chapter.split_lean_long_paragraphs(text),
            "at 300": new_chapter.split_lean_long_paragraphs(text, max_len=300),
        }) for number, text in enumerate((
            "สั้น\nสั้น", "\n".join(lines), "\n\n".join(("\n".join(lines), "ปกติ")),
            "\n".join((lines[0], "ประโยคยาว " * 200, lines[1])), "ก" * 1500, "")))

    def test_routes_match_the_old_engine(self):
        """Each route list must ask the same questions and settle on the same draft, report or error."""
        thai = "คนเฝ้าเดินกลับบ้าน"
        cases = [  # (stage, answer of each route in turn, text the outcome must contain)
            ("literal", ("", thai), '"literal_route_index": 1'),
            ("literal", ("", ""), "empty_stdout"),
            ("refine", (f"{thai} [...]", thai), '"refinement_fallback_used": true'),
            ("refine", (thai, thai), '"refinement_fallback_used": false'),
            ("refine", (f"{thai} [...]", f"{thai} […]"), "Refinement returned an omission placeholder."),
            ("qa", ("PASS: fine", "unused"), '"qa_fallback_used": false'),
            ("qa", ("FAIL: meaning changed", f'PASS: "went home" is "{thai}"'), '"qa_adjudication_failures"'),
            ("qa", ("FAIL: meaning changed", "PASS: fine"), '"qa_disagreement_unresolved": true'),
            ("qa", ("FAIL: meaning changed", "FAIL: still wrong"), "still wrong"),
            ("qa", ("", "PASS: fine"), '"qa_primary_failures"'),
            ("qa", ("", ""), "empty_stdout"),
        ]
        config = new_config.load_app_config(STAGE_CONFIG)
        outcomes = []
        for stage, answers, expected in cases:
            with self.subTest(stage=stage, answers=answers):
                result, requests = self._route_outcome(config, stage, answers, thai)
                outcomes.append((json.dumps([stage, answers], ensure_ascii=False), {"result": result, "requests": requests}))
                self.assertIn(expected, json.dumps(result, ensure_ascii=False))
        self.assert_pinned(outcomes, setting_masks(config))

    def _route_outcome(self, config, stage, answers, thai):
        requests = []

        def answer_request(runner, request, **_options):
            requests.append(request.to_dict())
            return new_types.ProviderResponse(provider=runner.spec.name, command=(), model=request.model,
                                              stdout=answers[("first", "second").index(request.model)])

        spec = config.providers["opencode_go"]
        block = new_types.TextBlock(block_id="b", chapter_id="ch001", source_text="The keeper went home.", source_language="en")
        common = {"config": config, "block": block, "glossary_subset": [], "style_profile_key": config.default_style_profile,
                  "literal_draft": new_types.LiteralDraft(block_id="b", chapter_id="ch001", source_text=block.source_text,
                                                          sentence_pairs=(new_types.LiteralSentencePair(block.source_text, thai),))}
        refined = new_types.RefinedDraft(block_id="b", chapter_id="ch001", refined_text=thai)
        call = {"literal": lambda: new_routes.run_literal(config, block),
                "refine": lambda: new_routes.run_refinement(**common, output_title="ชื่อ"),
                "qa": lambda: new_routes.run_qa(**common, refined_draft=refined)}[stage]
        with patch.object(type(config), "stage_routing_for", return_value=new_types.StageRouting(
            stage=stage, provider=spec.name, model="first",
        )), patch.object(type(config), "fallback_routes_for_stage", return_value=[(spec, "second")]), patch.object(
            new_base.ProviderRunner, "run_with_retry", answer_request
        ):
            return attempt(lambda: call().to_dict()), requests

    def test_command_line_matches_the_old_engine(self):
        # Every case must end before a run would create a folder.
        base = ["--config", str(STAGE_CONFIG), "--run-id", "r", "--chapters"]
        experiment = [*base, "1", "--mode", "experiment"]
        outside = str(ROOT / "Elsewhere")
        cases = [("options", option_table(lean_parser(new_batch.main)))]
        for options, expected in (
            (["--help"], "Run the chapter-aware Lean pipeline."),
            ([], "the following arguments are required"),
            ([*base, "1", "--run-id", "../r"], "--run-id must be a single safe directory name"),
            ([*base, "ch3-ch1"], "Invalid descending chapter range: ch3-ch1"),
            ([*base, "one"], "Invalid chapter id: one"),
            ([*base, " , "], "At least one chapter is required."),
            ([*base, "ch99999", "--dry-run"], "No fetched source found"),
            ([*base, "1", "--output-dir", outside], "production output is selected by the novel config"),
            ([*base, "1", "--checkpoint-dir", outside], "production checkpoint/trace paths must stay under"),
            (experiment, "experiment mode requires --output-dir and --trace-dir"),
            ([*experiment, "--output-dir", outside, "--trace-dir", outside], "experiment paths must stay under"),
        ):
            with self.subTest(options=options):
                code, stdout, stderr = command_outcome(new_batch.main, options)
                cases.append((" ".join(options) or "no options",
                              {"code": code, "stdout": without_usage(stdout), "stderr": without_usage(stderr)}))
                self.assertIn(expected, f"{code} {stdout} {stderr}")
        for chapters in ("1", "ch001-ch003", "2 - 4, ch003,7", "CH1-ch2"):
            cases.append((f"chapters: {chapters}", new_batch.parse_chapters(chapters)))
        self.assert_pinned(cases)

    def test_dry_run_and_resume_guard_match_the_old_engine(self):
        cases = []
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            novel_id = write_fixture_novel(root)
            base = ["--config", str(root / NOVEL_FOLDER / ".system/config.yaml"), "--run-id", "r", "--chapters", "ch001-ch002"]
            report_path = root / NOVEL_FOLDER / "04_Work/_lean_runs/r/lean_run_report.json"
            same = {"novel_id": novel_id, "run_id": "r", "chapters_requested": "1,2"}
            for options, report, expected in (
                (["--dry-run"], None, f"[DRY-RUN] {novel_id} ch002: "),
                (["--resume"], {**same, "novel_id": "other"}, "resume must keep the original novel"),
                (["--resume"], {**same, "run_id": "other"}, "resume must keep the original novel"),
                (["--resume"], {**same, "chapters_requested": "1"}, "resume must keep the original novel"),
            ):
                with self.subTest(options=options, report=report):
                    if report is not None:
                        write_file(report_path, json.dumps(report))
                    code, stdout, stderr = command_outcome(new_batch.main, [*base, *options])
                    cases.append((f"{options[0]} {json.dumps(report)}",
                                  {"code": code, "stdout": stdout, "stderr": without_usage(stderr)}))
                    self.assertIn(expected, stdout + stderr)
        self.assert_pinned(cases, {str(root): "<ROOT>"})

    def test_trace_metrics_match_the_old_engine(self):
        def event(stage, **response):
            return json.dumps({"schema": "novel.provider-trace.v1", "stage": stage, "response": response})

        cases = []
        silent = event("refinement", duration_seconds=1.5, usage=None)
        for events, cost_status in (
            ([event("qa_judge", duration_seconds=2, usage={"usage": {"prompt_tokens": 3, "total_tokens": 5, "cost": 0.5}}),
              event("qa_judge", failure_kind="timeout", usage={"completion_tokens": 2, "prompt_tokens": 1, "cost": 0.25}),
              silent, "{", '{"schema": "other"}'], "measured"),
            ([silent], "provider_did_not_report_cost"),
            ([], "provider_did_not_report_cost"),
        ):
            with self.subTest(events=len(events)), tempfile.TemporaryDirectory() as temporary:
                for index, text in enumerate(events):
                    write_file(Path(temporary) / f"{index}.json", text)
                metrics = new_gate.trace_metrics(Path(temporary))
                cases.append((f"{len(events)} events", metrics))
                self.assertEqual(metrics["cost_status"], cost_status)
        self.assert_pinned(cases)

    def _stage_outcome(self, config, stage, source, literal, refined, answer):
        requests = []

        def answer_request(request):
            requests.append(request.to_dict())
            return new_types.ProviderResponse(provider="demo", command=(), stdout=answer, model=request.model)

        draft = new_types.LiteralDraft(block_id="b", chapter_id="ch001", source_text=source,
                                       sentence_pairs=tuple(new_types.LiteralSentencePair(source, line)
                                                            for line in literal.splitlines()))
        common = {
            "config": config,
            "block": new_types.TextBlock(block_id="b", chapter_id="ch001", source_text=source, source_language="en"),
            "glossary_subset": [new_types.GlossaryEntry(original_term="keeper", thai_term="คนเฝ้า", category="role",
                                                        rejected_variants=("ผู้ดูแล",)),
                                new_types.GlossaryEntry(original_term="wall", thai_term="", category="")],
            "provider_runner": SimpleNamespace(spec=SimpleNamespace(name="demo"), run_with_retry=answer_request),
            "model": "m",
            "prompt_store": new_prompts.PromptStore(ROOT / "prompts/lean"),
        }
        if stage == "literal":
            call = lambda: new_translate.run_literal_translation_stage(**common)
        elif stage == "refine":
            call = lambda: new_refine.run_refine_stage(
                **common, literal_draft=draft, style_profile_key=config.default_style_profile, output_title="ชื่อ")
        else:
            call = lambda: new_qa.run_qa_stage(
                **common, literal_draft=draft,
                refined_draft=new_types.RefinedDraft(block_id="b", chapter_id="ch001", refined_text=refined))
        result = attempt(lambda: call().to_dict())
        return result, requests


if __name__ == "__main__":
    unittest.main()
