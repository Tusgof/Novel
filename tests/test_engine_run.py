"""Check the ported Lean run: assembly, chapter stages, the Sentinel gate and the batch command.

Most tests here existed for the old engine and now point at the new one.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import pkgutil
import re
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from novel_engine.config import load_app_config
from novel_engine.glossary import load_glossary_index
from novel_engine.providers.base import ProviderRunner
from novel_engine.replay.engines import load_engine
from novel_engine.run import batch, checkpoints
from novel_engine.run.chapter import (
    ChapterQualityError,
    _repair_refined_source_annotations,
    assemble_chapter_markdown,
    run_chapter,
    split_lean_long_paragraphs,
)
from novel_engine.run.gate import run_production_sentinel
from novel_engine.run.glossary_terms import harvest_candidates
from novel_engine.run.routes import run_literal
from novel_engine.types import ProviderResponse, RefinedDraft, TextBlock, WorkspacePaths
from tests.replay_fixture import CHAPTERS, NOVEL_FOLDER, scripted_run, write_fixture_novel
from tests.support import PinnedTestCase, ROOT, routed_models, setting_masks


CHECKPOINT_HASH = "novel_engine.run.chapter.checkpoint_input_hash"  # where a run looks it up
OHK_CONFIG = "One Hit Kill Swordmaster/.system/config.yaml"


class RunTestCase(unittest.TestCase):
    def setUp(self):
        # A run prints its report and leaves trace variables behind.
        for context in (patch.dict(os.environ), contextlib.redirect_stdout(io.StringIO())):
            self.enterContext(context)


class AssemblyTests(unittest.TestCase):
    def test_lean_assembly_removes_only_exact_leading_title_line_after_qa(self):
        title = "บทที่ 1: การเสี่ยง"
        body = title + "\n──────\n1.\nการเสี่ยงเป็นเรื่องสำคัญ\n\nตอนจบ"
        expected = "# " + title + "\n\n──────\n1.\nการเสี่ยงเป็นเรื่องสำคัญ\n\nตอนจบ\n"
        self.assertEqual(assemble_chapter_markdown(body, title=title), expected)
        source_title = "Chapter 1: Taking Risks"
        self.assertEqual(assemble_chapter_markdown(body.replace(title, source_title), title=title, source_title=source_title), expected)
        self.assertEqual(assemble_chapter_markdown(body.replace(title, "**" + title + "**"), title=title), expected)

    def test_lean_assembly_preserves_unknown_inline_and_later_title_like_story_text(self):
        title = "บทที่ 1: การเสี่ยง"
        for body in (
            "การเสี่ยงเป็นเรื่องสำคัญ\n\nตอนจบ",
            title + " ผมอ่านออกเสียงแล้วเดินจากไป",
            "บทที่ 2: คนละตอน\n\nการเสี่ยงเป็นเรื่องสำคัญ",
            "การเสี่ยงเป็นเรื่องสำคัญ\n\n" + title + "\n\nตอนจบ",
            "“" + title + "”\n\nการเสี่ยงเป็นเรื่องสำคัญ",
        ):
            self.assertEqual(assemble_chapter_markdown(body, title=title), f"# {title}\n\n{body}\n")


class CheckpointTests(unittest.TestCase):
    def test_lean_checkpoint_rejects_changed_dependency_hash(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "checkpoint.json"
        inputs = {"stage": "refinement", "source_hash": "source-v1", "glossary_hash": "glossary-v1",
                  "prompt_hash": "prompt-v1", "dependencies": {"literal_hash": "literal-v1"}}
        expected = checkpoints.checkpoint_input_hash(**inputs)
        path.write_text(json.dumps({"input_hash": expected, "draft": {}}), encoding="utf-8")
        self.assertIsNotNone(checkpoints.read_matching_checkpoint(path, expected))
        changed = checkpoints.checkpoint_input_hash(**{**inputs, "glossary_hash": "glossary-v2"})
        self.assertIsNone(checkpoints.read_matching_checkpoint(path, changed))


def signature(text: str) -> str:
    return re.sub(r"\s+", "", text)


class LeanDenseParagraphTests(unittest.TestCase):
    def test_short_paragraph_is_unchanged(self):
        text = "บรรทัดสั้น\nบรรทัดสั้นอีกบรรทัด"
        self.assertEqual(split_lean_long_paragraphs(text), text)

    def test_long_paragraph_splits_at_existing_lines_and_preserves_content(self):
        lines = [f"บรรทัดที่ {index} " + "ก" * 180 for index in range(6)]
        text = "\n\n".join(["\n".join(lines), "paragraph ปกติ"])
        result = split_lean_long_paragraphs(text, max_len=700)
        self.assertEqual(signature(result), signature(text))
        self.assertIn("\n\nparagraph ปกติ", result)
        for paragraph in result.split("\n\n"):
            self.assertLessEqual(len(paragraph), 700)

    def test_long_unbroken_line_falls_back_to_sentence_split(self):
        line = " ".join(["ประโยคยาว" * 20] * 4)
        result = split_lean_long_paragraphs(line, max_len=700)
        self.assertEqual(signature(result), signature(line))
        self.assertGreater(len(result.split("\n\n")), 1)

    def test_split_is_idempotent(self):
        lines = [f"บรรทัด {index} " + "ข" * 200 for index in range(4)]
        once = split_lean_long_paragraphs("\n".join(lines), max_len=700)
        twice = split_lean_long_paragraphs(once, max_len=700)
        self.assertEqual(once, twice)


class RepairMetadataTests(unittest.TestCase):
    def test_lean_repair_removes_cjk_source_annotations_before_qa(self):
        draft = RefinedDraft(
            block_id="ch013-assembled",
            chapter_id="ch013",
            refined_text="ตัวอักษร 'โย่ว (右 - ขวา)' และ 'ขีดปัดซ้าย (撇)'",
            provider="fixture",
            style_profile="dark_fantasy",
            source_text="source",
        )
        repaired = _repair_refined_source_annotations(draft)
        self.assertNotRegex(repaired.refined_text, r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
        self.assertIn("ตัวอักษร 'โย่ว'", repaired.refined_text)
        self.assertEqual(repaired.metadata["source_script_annotation_repairs"], [{"type": "paren_cjk", "count": "2"}])

    def test_tdu_repair_normalizes_observed_names_and_typos(self):
        draft = RefinedDraft(
            block_id="ch017-assembled",
            chapter_id="ch017",
            refined_text=(
                "\u0e09\u0e35\u0e0b\u0e35\u0e48\u0e22 \u0e2e\u0e27\u0e32\u0e2d\u0e35\u0e42\u0e21\u0e48 "
                "\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e48\u0e32 \u0e1e\u0e27\u0e01\u0e40\u0e23\u0e08\u0e30 \u0e04\u0e48\u0e2d\u0e19\u0e01 "
                "\u0e40\u0e18\u0e08\u0e30 \u0e40\u0e02\u0e49\u0e32\u0e23\u0e39\u0e49\u0e14\u0e35\u0e27\u0e48\u0e32 "
                "\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e35\u0e48\u0e15\u0e32\u0e25\u0e07 \u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e37\u0e19\u0e2d\u0e22\u0e39\u0e48"
            ),
            provider="fixture",
            style_profile="dark_fantasy",
            source_text="source",
        )
        repaired = _repair_refined_source_annotations(draft, novel_id="ten-day-ultimatum")
        self.assertIn("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22", repaired.refined_text)
        self.assertIn("\u0e2b\u0e32\u0e19\u0e2d\u0e35\u0e42\u0e21\u0e48", repaired.refined_text)
        self.assertIn("\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e32", repaired.refined_text)
        self.assertIn("\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e32\u0e08\u0e30", repaired.refined_text)
        self.assertIn("\u0e04\u0e48\u0e2d\u0e19\u0e02\u0e49\u0e32\u0e07", repaired.refined_text)
        self.assertIn("\u0e40\u0e18\u0e2d\u0e08\u0e30", repaired.refined_text)
        self.assertIn("\u0e40\u0e02\u0e32\u0e23\u0e39\u0e49\u0e14\u0e35\u0e27\u0e48\u0e32", repaired.refined_text)
        self.assertIn("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e2b\u0e23\u0e35\u0e48\u0e15\u0e32\u0e25\u0e07", repaired.refined_text)
        self.assertIn("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e22\u0e37\u0e19\u0e2d\u0e22\u0e39\u0e48", repaired.refined_text)
        self.assertEqual(repaired.metadata["tdu_repairs"], [
            {"source": source, "target": target, "count": "1"} for source, target in (
                ("ฉีซี่ย", "ฉีเซี่ย"), ("ฮวาอีโม่", "หานอีโม่"), ("พวกเข่า", "พวกเขา"), ("พวกเรจะ", "พวกเราจะ"),
                ("ค่อนก", "ค่อนข้าง"), ("เธจะ", "เธอจะ"), ("เข้ารู้ดีว่า", "เขารู้ดีว่า"),
                ("ฉีเซี่ยี่ตาลง", "ฉีเซี่ยหรี่ตาลง"), ("ฉีเซี่ยืนอยู่", "ฉีเซี่ยยืนอยู่"))])


class ChapterRunTests(RunTestCase):
    def test_real_lean_keeps_source_heading_for_qa_but_not_duplicate_reader_heading(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = load_app_config(ROOT / OHK_CONFIG)
            config.workspace = WorkspacePaths.from_root(Path(temporary))
            config.workspace.system.mkdir(parents=True)
            (config.workspace.system / "lean_voice.md").write_text("fixture", encoding="utf-8")
            config.workspace.glossary_dir.mkdir()
            raw = config.workspace.raw / "ch001"
            raw.mkdir(parents=True)
            source_title = "Chapter 1: Taking Risks"
            (raw / "source.json").write_text(json.dumps({"novel_id": config.novel_id, "chapter_id": "ch001",
                "title": source_title, "source_language": "en", "raw_text": source_title + "\n1.\nTaking risks was important."}), encoding="utf-8")
            titles = config.workspace.work / "ch001"
            titles.mkdir(parents=True)
            thai_title = "บทที่ 1: การเสี่ยง"
            (titles / "title.json").write_text(json.dumps({"thai_title": thai_title}), encoding="utf-8")
            thai = thai_title + "\n1.\nการเสี่ยงเป็นเรื่องสำคัญ"
            calls = []
            def transport(_runner, request, **kwargs):
                calls.append(request.stage)
                if request.stage == "refinement":
                    self.assertIn("AUTHORITATIVE THAI TITLE", request.prompt)
                    self.assertIn(thai_title, request.prompt)
                if request.stage == "qa_judge":
                    self.assertIn(source_title, request.prompt)
                    self.assertIn(thai, request.prompt)
                text = {"literal_translation": thai, "refinement": thai, "qa_judge": "PASS: Exact source preserved.", "term_harvest": "[]"}[request.stage]
                return ProviderResponse(provider=request.provider, command=("mock",), stdout=text, model=request.model, stage=request.stage)
            staged = config.workspace.work / "_lean_runs/fixture/_staged_output"
            with patch.object(ProviderRunner, "run_with_retry", new=transport):
                result = run_chapter(config, "ch001", "fixture", staged, staged.parent / "trace", checkpoint_root=staged.parent)
            self.assertTrue(result["qa_passed"])
            self.assertEqual((staged / "ch001/ch001.md").read_text(encoding="utf-8"), "# " + thai_title + "\n\n1.\nการเสี่ยงเป็นเรื่องสำคัญ\n")
            self.assertFalse(config.workspace.output.exists())
            # Only changing the sidecar must invalidate refinement and its
            # dependents even though source/literal/prompt files are unchanged.
            thai_title = "บทที่ 1: ความสำคัญของการเสี่ยง"
            thai = thai_title + "\n1.\nการเสี่ยงเป็นเรื่องสำคัญ"
            (titles / "title.json").write_text(json.dumps({"thai_title": thai_title}), encoding="utf-8")
            with patch.object(ProviderRunner, "run_with_retry", new=transport):
                resumed = run_chapter(config, "ch001", "fixture", staged, staged.parent / "trace", checkpoint_root=staged.parent, resume=True)
            self.assertEqual(calls, ["literal_translation", "refinement", "qa_judge", "term_harvest", "refinement", "qa_judge", "term_harvest"])
            self.assertEqual(resumed["reused_stages"], ["literal_translation"])
            self.assertEqual((staged / "ch001/ch001.md").read_text(encoding="utf-8"), "# " + thai_title + "\n\n1.\nการเสี่ยงเป็นเรื่องสำคัญ\n")

    def test_real_lean_stages_use_shared_prompts_and_local_formatter(self):
        # Only the provider transport is mocked; prompt rendering and stages run.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = load_app_config(ROOT / OHK_CONFIG)
            config.workspace = WorkspacePaths.from_root(root)
            config.workspace.system.mkdir(parents=True)
            shutil.copyfile(ROOT / "One Hit Kill Swordmaster/.system/lean_voice.md", config.workspace.system / "lean_voice.md")
            config.workspace.glossary_dir.mkdir()
            source_dir = config.workspace.raw / "ch001"
            source_dir.mkdir(parents=True)
            source_text = "A swordsman returned home.\n\nHe opened the door."
            (source_dir / "source.json").write_text(json.dumps({
                "novel_id": config.novel_id, "chapter_id": "ch001", "title": "",
                "source_language": "en", "raw_text": source_text,
            }), encoding="utf-8")
            title_dir = config.workspace.work / "ch001"
            title_dir.mkdir(parents=True)
            (title_dir / "title.json").write_text(json.dumps({"thai_title": "บทที่ 1"}), encoding="utf-8")
            thai = "\u0e19\u0e31\u0e01\u0e14\u0e32\u0e1a\u0e01\u0e25\u0e31\u0e1a\u0e1a\u0e49\u0e32\u0e19\n\n\u0e40\u0e02\u0e32\u0e40\u0e1b\u0e34\u0e14\u0e1b\u0e23\u0e30\u0e15\u0e39"
            requests = []

            def fake_transport(_runner, request, **kwargs):
                requests.append(request)
                self.assertNotIn("{{", request.prompt)
                if request.stage == "refinement":
                    self.assertIn(source_text, request.prompt)
                    self.assertIn("ORIGINAL SOURCE", request.prompt)
                text = {"literal_translation": thai, "refinement": thai, "qa_judge": "PASS: Complete.", "term_harvest": "[]"}[request.stage]
                return ProviderResponse(provider=request.provider, command=("mock",), stdout=text, model=request.model, stage=request.stage)

            staged = config.workspace.work / "_lean_runs/fixture/_staged_output"
            checkpoints = staged.parent
            with patch.object(ProviderRunner, "run_with_retry", new=fake_transport), patch.dict(os.environ, {}, clear=False):
                result = run_chapter(config, "ch001", "fixture", staged, checkpoints / "trace", checkpoint_root=checkpoints)
                self.assertTrue(result["qa_passed"])
                self.assertEqual(result["formatter_provider"], "local")
                self.assertEqual([item.stage for item in requests], ["literal_translation", "refinement", "qa_judge", "term_harvest"])
                self.assertIn(source_text, requests[2].prompt)
                self.assertFalse(config.workspace.output.exists())
                resumed = run_chapter(config, "ch001", "fixture", staged, checkpoints / "trace", checkpoint_root=checkpoints, resume=True)
                self.assertEqual(len(requests), 4)
                self.assertEqual(len(resumed["reused_stages"]), 5)

    def test_literal_and_harvest_use_configured_fallback_routes(self):
        config = load_app_config(ROOT / OHK_CONFIG)
        fallback = (config.providers["openrouter"], "fixture-fallback")
        requests = []

        def fake_transport(_runner, request, **kwargs):
            requests.append(request)
            is_fallback = request.model == "fixture-fallback"
            if request.stage == "literal_translation":
                text = "\u0e40\u0e02\u0e32\u0e01\u0e25\u0e31\u0e1a\u0e1a\u0e49\u0e32\u0e19" if is_fallback else ""
            else:
                text = "[]" if is_fallback else "{}"
            return ProviderResponse(provider=request.provider, command=("mock",), stdout=text, model=request.model)

        with patch.object(type(config), "fallback_routes_for_stage", return_value=[fallback]), patch.object(
            ProviderRunner, "run_with_retry", new=fake_transport
        ), patch.dict(os.environ, {}, clear=False):
            block = TextBlock(block_id="ch001-block-001", chapter_id="ch001", block_index=1, source_text="He went home.", source_language="en")
            draft = run_literal(config, block)
            self.assertEqual(draft.metadata["literal_route_index"], 1)
            self.assertEqual(harvest_candidates(
                config=config, chapter_id="ch001", source_text=block.source_text,
                final_text=draft.sentence_pairs[0].literal_sentence, run_id="fixture", trace_dir=ROOT,
            ), [])
        self.assertEqual([request.model for request in requests][1::2], ["fixture-fallback", "fixture-fallback"])


class SentinelTests(RunTestCase):
    def test_staged_sentinel_ignores_old_product_and_other_novels(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "scripts").mkdir()
            for name in ("sentinel_quality_report.py", "check_output_quality_guardrails.py"):
                shutil.copyfile(ROOT / "scripts" / name, root / "scripts" / name)
            (root / "00_Config").mkdir()
            novels = [{"slug": slug, "folder": folder} for slug, folder in (("fixture", "Selected"), ("other", "Other"))]
            (root / "00_Config/novel_registry.json").write_text(json.dumps({"novels": novels}), encoding="utf-8")
            staged = root / "Selected/04_Work/_lean_runs/test/_staged_output"
            paths = (staged / "ch001/ch001.md", root / "Selected/05_Output/ch001/ch001.md", root / "Other/05_Output/ch001/ch001.md", root / "MoonRead/content/generated/books/fixture/chapters/ch001.md")
            for path in paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# Title\n\n\u0e21\u0e35\u0e40\u0e25\u0e02 \u0e51\n", encoding="utf-8")
            paths[0].write_text("# Title\n\n\u0e40\u0e19\u0e37\u0e49\u0e2d\u0e40\u0e23\u0e37\u0e48\u0e2d\u0e07\n", encoding="utf-8")
            # A valid staged product needs original source for semantic coverage.
            # Keep the isolation oracle unchanged; missing source has its own test.
            for cid in ("ch001", "ch002"):
                raw = root / "Selected/03_Raw" / cid
                raw.mkdir(parents=True)
                (raw / "source.json").write_text('{"raw_text": "A story."}', encoding="utf-8")
            config = SimpleNamespace(novel_id="fixture", workspace=SimpleNamespace(root=root / "Selected"))
            with patch.dict(os.environ, {"NOVEL_SENTINEL_SKIP_EXISTING_GUARDRAILS": "1"}):
                result = run_production_sentinel(config, run_id="test", chapters="ch001", staged_output_root=staged)
                self.assertFalse(result["failed"], result)
                first_report = Path(result["json_path"])
                self.assertIn("lean-test-ch001_", first_report.name)
                self.assertIn("generated", first_report.parts)
                second_chapter = staged / "ch002/ch002.md"
                second_chapter.parent.mkdir(parents=True)
                second_chapter.write_text(paths[0].read_text(encoding="utf-8"), encoding="utf-8")
                second_result = run_production_sentinel(config, run_id="test", chapters="ch002", staged_output_root=staged)
                self.assertNotEqual(first_report, Path(second_result["json_path"]))
                self.assertEqual(json.loads(first_report.read_text(encoding="utf-8"))["chapters"], "ch001")
                paths[0].write_text("# Title\n\n\u0e21\u0e35\u0e40\u0e25\u0e02 \u0e51\n", encoding="utf-8")
                result = run_production_sentinel(config, run_id="test", chapters="ch001", staged_output_root=staged)
                self.assertTrue(result["failed"], result)
                self.assertEqual(os.environ["NOVEL_SENTINEL_SKIP_EXISTING_GUARDRAILS"], "1")

    def test_real_lean_staging_hook_rejects_chinese_drift_without_touching_product(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            novel = root / "Novel"
            for folder in ("scripts", "00_Config", "Novel/01_Glossary", "Novel/03_Raw/ch140", "Novel/05_Output/ch140"):
                (root / folder).mkdir(parents=True)
            for name in ("sentinel_quality_report.py", "check_output_quality_guardrails.py"):
                shutil.copyfile(ROOT / "scripts" / name, root / "scripts" / name)
            (root / "00_Config/novel_registry.json").write_text(json.dumps({"novels": [{
                "slug": "deep-sea-embers", "folder": "Novel", "raw_dir": "03_Raw", "output_dir": "05_Output"}]}), encoding="utf-8")
            (novel / "01_Glossary/审判官.md").write_text(
                "---\noriginal_term: 审判官\nthai_term: ตุลาการ\nstatus: approved\ncategory: title\n---\n", encoding="utf-8")
            (novel / "03_Raw/ch140/source.json").write_text(json.dumps({"raw_text": "审判官走进来。"}), encoding="utf-8")
            final = novel / "05_Output/ch140/ch140.md"
            final.write_text("# บทที่ 140: เรื่อง\n\nตุลาการเดิมที่ต้องคงไว้\n", encoding="utf-8")
            before = final.read_bytes()
            staged = novel / "04_Work/_lean_runs/probe/_staged_output"
            path = staged / "ch140/ch140.md"
            path.parent.mkdir(parents=True)
            path.write_text("# บทที่ 140: เรื่อง\n\nชื่อที่ผิด\n", encoding="utf-8")
            config = SimpleNamespace(novel_id="deep-sea-embers", workspace=SimpleNamespace(root=novel))
            result = run_production_sentinel(config, run_id="probe", chapters="ch140", staged_output_root=staged)
            self.assertTrue(result["failed"])
            self.assertIn("generated", Path(result["json_path"]).parts)
            self.assertEqual(final.read_bytes(), before)

    def test_sentinel_serves_a_novel_under_the_novels_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / "scripts").mkdir()
            novel = root / "novels/demo"
            novel.mkdir(parents=True)
            (root / "scripts/sentinel_quality_report.py").write_text(
                "import os\n"
                "def generate_sentinel_report(**options):\n"
                "    root = os.environ['NOVEL_SENTINEL_WORKSPACE_ROOT']\n"
                "    return {'counts': {}, 'failed': False, 'json_path': root,\n"
                "            'md_path': os.environ['NOVEL_SENTINEL_REPORT_ROOT']}\n", encoding="utf-8")
            config = SimpleNamespace(novel_id="demo", workspace=SimpleNamespace(root=novel))
            result = run_production_sentinel(config, run_id="r", chapters="ch001", staged_output_root=root / "staged")
            self.assertEqual((result["json_path"], result["md_path"]), (str(root), str(root / "07_Reports/generated")))


class ProductionRunTests(RunTestCase):
    def test_partial_promotion_is_reported_when_later_disk_write_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            workspace = SimpleNamespace(root=root, work=root / "04_Work", output=root / "05_Output", glossary_dir=root / "01_Glossary")
            config = SimpleNamespace(novel_id="fixture", workspace=workspace)
            workspace.glossary_dir.mkdir()
            for chapter in ("ch001", "ch002"):
                existing = workspace.output / chapter / f"{chapter}.md"
                existing.parent.mkdir(parents=True)
                existing.write_text("# Existing\n", encoding="utf-8")

            def fake_chapter(config, chapter_id, run_id, output_dir, trace_dir, **kwargs):
                path = output_dir / chapter_id / f"{chapter_id}.md"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# Candidate\n", encoding="utf-8")
                return {"chapter_id": chapter_id, "staged_output": str(path)}

            real_replace = os.replace

            def replace_with_disk_failure(source, destination):
                if Path(destination) == workspace.output / "ch002/ch002.md":
                    raise OSError("simulated disk failure")
                return real_replace(source, destination)

            with patch.object(batch, "load_app_config", return_value=config), patch.object(
                batch, "run_chapter", side_effect=fake_chapter
            ), patch.object(batch, "run_production_sentinel", return_value={"failed": False}), patch.object(
                os, "replace", side_effect=replace_with_disk_failure
            ), contextlib.redirect_stdout(io.StringIO()), patch.dict(os.environ, {}, clear=False):
                self.assertEqual(batch.main(["--config", "fixture.yaml", "--chapters", "ch001-ch002", "--run-id", "disk-failure"]), 2)
            report = json.loads((workspace.work / "_lean_runs/disk-failure/lean_run_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "blocked")
            self.assertEqual(report["promoted_outputs"], [str(workspace.output / "ch001/ch001.md")])
            self.assertEqual((workspace.output / "ch002/ch002.md").read_text(encoding="utf-8"), "# Existing\n")

    def test_production_promotes_only_after_sentinel_passes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = SimpleNamespace(
                root=root,
                work=root / "04_Work",
                output=root / "05_Output",
                glossary_dir=root / "01_Glossary",
            )
            config = SimpleNamespace(novel_id="fixture", workspace=workspace)
            workspace.work.mkdir(parents=True)
            workspace.output.mkdir(parents=True)
            workspace.glossary_dir.mkdir()

            def fake_chapter(config, chapter_id, run_id, output_dir, trace_dir, **kwargs):
                path = output_dir / chapter_id
                path.mkdir(parents=True, exist_ok=True)
                output = path / f"{chapter_id}.md"
                output.write_text("# Candidate\n\nnew\n", encoding="utf-8")
                return {"chapter_id": chapter_id, "staged_output": str(output)}

            with patch.object(batch, "load_app_config", return_value=config), patch.object(
                batch, "run_chapter", side_effect=fake_chapter
            ), patch.object(
                batch,
                "run_production_sentinel",
                return_value={"counts": {"blocker": 0, "major": 0}, "failed": False},
            ):
                self.assertEqual(
                    batch.main(
                        [
                            "--config",
                            "fixture.yaml",
                            "--chapters",
                            "ch001-ch001",
                            "--run-id",
                            "fixture-pass",
                        ]
                    ),
                    0,
                )
            self.assertEqual((workspace.output / "ch001/ch001.md").read_text(encoding="utf-8"), "# Candidate\n\nnew\n")

    def test_production_quarantines_sentinel_block_without_overwriting_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = SimpleNamespace(
                root=root,
                work=root / "04_Work",
                output=root / "05_Output",
                glossary_dir=root / "01_Glossary",
            )
            config = SimpleNamespace(novel_id="fixture", workspace=workspace)
            workspace.work.mkdir(parents=True)
            workspace.output.mkdir(parents=True)
            workspace.glossary_dir.mkdir()
            existing = workspace.output / "ch001/ch001.md"
            existing.parent.mkdir(parents=True)
            existing.write_text("# Existing\n\nkeep\n", encoding="utf-8")

            def fake_chapter(config, chapter_id, run_id, output_dir, trace_dir, **kwargs):
                path = output_dir / chapter_id
                path.mkdir(parents=True, exist_ok=True)
                output = path / f"{chapter_id}.md"
                output.write_text("# Unsafe candidate\n", encoding="utf-8")
                return {"chapter_id": chapter_id, "staged_output": str(output)}

            with patch.object(batch, "load_app_config", return_value=config), patch.object(
                batch, "run_chapter", side_effect=fake_chapter
            ), patch.object(
                batch,
                "run_production_sentinel",
                return_value={"counts": {"blocker": 1, "major": 0}, "failed": True},
            ):
                self.assertEqual(
                    batch.main(
                        [
                            "--config",
                            "fixture.yaml",
                            "--chapters",
                            "ch001",
                            "--run-id",
                            "fixture-blocked",
                        ]
                    ),
                    0,
                )
            self.assertEqual(existing.read_text(encoding="utf-8"), "# Existing\n\nkeep\n")

    def test_production_continues_after_chapter_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            workspace = SimpleNamespace(
                root=root,
                work=root / "04_Work",
                output=root / "05_Output",
                glossary_dir=root / "01_Glossary",
            )
            config = SimpleNamespace(novel_id="fixture", workspace=workspace)
            workspace.work.mkdir(parents=True)
            workspace.glossary_dir.mkdir(parents=True)

            def fake_chapter(config, chapter_id, run_id, output_dir, trace_dir, **kwargs):
                if chapter_id == "ch001":
                    raise ChapterQualityError("QA hard-fail: known chapter-local defect")
                path = output_dir / chapter_id
                path.mkdir(parents=True, exist_ok=True)
                output = path / f"{chapter_id}.md"
                output.write_text("# Candidate\n", encoding="utf-8")
                return {"chapter_id": chapter_id, "staged_output": str(output)}

            with patch.object(batch, "load_app_config", return_value=config), patch.object(
                batch, "run_chapter", side_effect=fake_chapter
            ), patch.object(
                batch,
                "run_production_sentinel",
                return_value={"counts": {"blocker": 0, "major": 0}, "failed": False},
            ):
                self.assertEqual(
                    batch.main(
                        [
                            "--config",
                            "fixture.yaml",
                            "--chapters",
                            "ch001-ch002",
                            "--run-id",
                            "fixture-partial",
                        ]
                    ),
                    0,
                )
            report = json.loads((workspace.work / "_lean_runs/fixture-partial/lean_run_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "partial")
            self.assertEqual([item["chapter_id"] for item in report["quarantined_chapters"]], ["ch001"])
            self.assertEqual(report["promoted_outputs"], [str(workspace.output / "ch002/ch002.md")])
            self.assertTrue((workspace.output / "ch002/ch002.md").is_file())

    def test_production_rejects_paths_outside_selected_novel_before_provider_calls(self):
        config = load_app_config(ROOT / OHK_CONFIG)
        for options in (
            ["--run-id", "../escape"],
            ["--run-id", "fixture", "--checkpoint-dir", str(ROOT / "Deep Sea Embers/04_Work")],
            ["--run-id", "fixture", "--output-dir", str(config.workspace.output)],
        ):
            with self.subTest(options=options), patch.object(batch, "run_chapter") as provider_work:
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    batch.main(["--config", str(config.config_path), "--chapters", "ch001", *options])
                provider_work.assert_not_called()


class FixtureRunTestCase(RunTestCase, PinnedTestCase):
    """Run the invented chapters through the engine."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "ws"
        self.novel = self.root / NOVEL_FOLDER

    def _new_workspace(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)
        write_fixture_novel(self.root)

    def _run_engine(self, *options: str, harvest: str = "[]") -> int:
        engine = load_engine("novel_engine")
        with patch.dict(os.environ), patch.object(engine.runner_cls, "run", scripted_run(engine, harvest=harvest)):
            return engine.main(["--config", str(self.novel / ".system/config.yaml"), "--chapters", ",".join(CHAPTERS),
                                "--run-id", "exp", *options])

    def _config(self):
        return load_app_config(ROOT / OHK_CONFIG)  # the workspace holds a copy of these settings

    def _masks(self) -> dict[str, str]:
        return {**setting_masks(self._config()), str(self.root): "<ROOT>"}

    def _check_models(self, report: dict) -> None:
        """Check the models a report names against the novel's settings; the pinned report leaves them out."""
        for chapter in report["chapters"]:
            for stage, name in (("refinement", "refinement"), ("qa_judge", "qa")):
                if metadata := chapter.get(f"{name}_metadata"):
                    self.assertEqual(metadata["model"], routed_models(self._config(), stage)[metadata[f"{name}_route_index"]])


class ErrorPathTests(FixtureRunTestCase):
    """Reach the error branches of a production run; each must end as it did in the old engine."""

    def _production(self, *options: str, harvest: str = "[]") -> dict:
        """Return the exit code and the report without what depends on the time of the run."""
        code = self._run_engine(*options, harvest=harvest)
        report = json.loads((self.novel / "04_Work/_lean_runs/exp/lean_run_report.json").read_text(encoding="utf-8"))
        del report["started_at"], report["finished_at"], report["metrics"]["provider_seconds"]
        del report["sentinel"]  # its report files are named after the time
        for chapter in report["chapters"]:
            chapter.pop("sentinel", None)
        self._check_models(report)
        return {"code": code, **report}

    def _fresh(self, *, prepare=lambda: None, harvest: str = "[]") -> dict:
        self._new_workspace()
        prepare()
        return self._production(harvest=harvest)

    def test_a_missing_sentinel_blocks_the_run_and_promotes_nothing(self):
        script = self.root / "scripts/sentinel_quality_report.py"
        result = self._fresh(prepare=script.unlink)
        self.assertEqual((result["code"], result["status"]), (2, "blocked"))
        self.assertEqual(result["error"], f"ProductionGateError: Shared Sentinel is missing: {script}")
        self.assertEqual([chapter["status"] for chapter in result["chapters"]], ["staged", "quarantined"])
        self.assertEqual(result["promoted_outputs"], [])
        self.assertFalse((self.novel / "05_Output").exists())
        self.assert_pinned([("result", result)], self._masks())

    def test_text_that_fails_the_formatting_check_is_quarantined(self):
        with patch.dict(CHAPTERS["ch001"], thai=CHAPTERS["ch001"]["thai"] + "\n\nClaude"):
            result = self._fresh()
        self.assertEqual((result["code"], result["status"]), (0, "partial"))
        self.assertEqual(result["quarantined_chapters"][0], {
            "chapter_id": "ch001",
            "error": "ChapterQualityError: Lean formatting validation failed for ch001: provider/meta marker: claude"})
        self.assertEqual(result["promoted_outputs"], [])
        self.assertFalse((self.novel / "04_Work/_lean_runs/exp/_staged_output/ch001").exists())
        self.assert_pinned([("result", result)], self._masks())

    def test_a_missing_title_sidecar_blocks_the_run_before_any_provider_call(self):
        """Named source titles must be ready before any translation provider call."""
        self._new_workspace()
        (self.novel / "04_Work/ch001/title.json").unlink()
        answer = scripted_run(load_engine("novel_engine"))
        calls = []

        def record(runner, request, **kwargs):
            calls.append(request.stage)
            return answer(runner, request, **kwargs)

        with patch.object(ProviderRunner, "run", record):
            code = batch.main(["--config", str(self.novel / ".system/config.yaml"), "--chapters", "ch001",
                               "--run-id", "exp"])

        report = json.loads((self.novel / "04_Work/_lean_runs/exp/lean_run_report.json").read_text(encoding="utf-8"))
        self.assertEqual((code, report["status"]), (2, "blocked"))
        self.assertTrue(report["error"].startswith("RuntimeError: Missing Thai title sidecar for ch001"), report["error"])
        self.assertEqual(calls, [])

    def test_a_malformed_term_harvest_answer_blocks_the_run(self):
        cases = []
        for harvest, error in (("{}", "ValueError: term_harvest must return a JSON array"),
                               ("no terms", "JSONDecodeError: Expecting value: line 1 column 1 (char 0)")):
            with self.subTest(harvest):
                result = self._fresh(harvest=harvest)
                cases.append((harvest, result))
                self.assertEqual((result["code"], result["status"], result["error"]), (2, "blocked", error))
                self.assertEqual((result["chapters"], result["promoted_outputs"]), ([], []))
        # Items that name no usable term are left out and the run goes on.
        result = self._fresh(harvest=json.dumps(["x", {"original_term": "lantern"}, {"original_term": "absent",
                                                                                 "observed_thai": "โคม"}]))
        self.assertEqual((result["code"], result["chapters"][0]["glossary_proposed_count"]), (0, 0))
        self.assert_pinned([*cases, ("unusable items", result)], self._masks())

    def test_an_unreadable_checkpoint_is_made_again(self):
        stages = {"literal_checkpoint.json": "literal_translation", "refined_checkpoint.json": "refinement",
                  "qa_checkpoint.json": "qa_judge", "formatted_checkpoint.json": "formatting",
                  "glossary_review.json": "term_harvest"}
        checkpoints = self.novel / "04_Work/_lean_runs/exp/ch001"
        self._new_workspace()
        self._production()
        cases = []
        for name, stage in stages.items():
            before = (checkpoints / name).read_bytes()
            (checkpoints / name).write_text("{", encoding="utf-8")
            result = self._production("--resume")
            cases.append((name, result))
            with self.subTest(damaged=name):
                self.assertEqual(result["chapters"][0]["reused_stages"],
                                 [other for other in stages.values() if other != stage])
                self.assertEqual((checkpoints / name).read_bytes(), before)
        self.assert_pinned(cases, self._masks())


class ExperimentModeTests(FixtureRunTestCase):
    def _run(self) -> tuple[dict, dict[str, str]]:
        """Return the report without its times and the other files outside the trace."""
        self._new_workspace()
        experiment = self.novel / "04_Work/exp"
        harvest = json.dumps([
            {"original_term": "lantern", "observed_thai": "โคม", "confidence": "high", "evidence": "lit a lantern"},
            {"original_term": "river", "observed_thai": "แม่น้ำ", "confidence": "low"},
        ], ensure_ascii=False)
        code = self._run_engine("--mode", "experiment", "--output-dir", str(experiment),
                                "--trace-dir", str(experiment / "trace"), harvest=harvest)
        self.assertEqual(code, 2)  # the second chapter fails QA, which stops an experiment
        self.assertFalse((self.novel / "05_Output").exists())
        # Trace files are named by time and a random ID and hold times, so they never compare equal;
        # the report's metrics count the calls they record.
        files = {path.relative_to(experiment).as_posix(): path.read_bytes().decode("utf-8")
                 for path in experiment.rglob("*") if path.is_file() and "trace" not in path.parts}
        report = json.loads(files.pop("lean_run_report.json"))
        del report["started_at"], report["finished_at"], report["metrics"]["provider_seconds"]
        self._check_models(report)
        return report, files

    def _digest_names(self, files: dict[str, str]) -> dict[str, str]:
        """Name the digests that follow the novel's settings or the workspace path, worked out apart from the run."""
        config = load_app_config(self.novel / Path(OHK_CONFIG).relative_to(NOVEL_FOLDER))
        glossary = [entry.to_dict() for entry in load_glossary_index(self.novel / "01_Glossary").values()]
        promoted = json.loads(files["experiment_glossary_approved.json"])
        return {
            checkpoints.pipeline_prompt_digest(config): "<HASH of prompts and settings>",
            checkpoints.digest(glossary): "<HASH of the glossary>",
            checkpoints.digest([*glossary, *promoted]): "<HASH of the glossary with the promoted term>",
            **{checkpoints.digest(json.loads(files[f"{chapter_id}/refined_checkpoint.json"])["draft"]):
               f"<HASH of refined {chapter_id}>" for chapter_id in CHAPTERS},
        }

    def test_experiment_mode_writes_the_same_report_as_the_old_engine(self):
        hashed = []  # (what a stage's input hash was made from, the hash)
        make_hash = pkgutil.resolve_name(CHECKPOINT_HASH)

        def record_hash(**inputs):
            hashed.append((inputs, make_hash(**inputs)))
            return hashed[-1][1]

        with patch(CHECKPOINT_HASH, record_hash):
            report, files = self._run()
        self.assertEqual((report["status"], report["error"][:20]), ("blocked", "ChapterQualityError:"))
        self.assertEqual(report["experiment_glossary_promoted_terms"], ["lantern"])
        self.assertEqual(report["metrics"]["calls_by_stage"],
                         {"literal_translation": 2, "refinement": 2, "qa_judge": 3, "term_harvest": 1})  # a FAIL asks twice
        self.assertIn("ch001/ch001.md", files)
        # The input hashes cover the novel's settings: pin what each is made from, and the files without them.
        hashes = [found for text in files.values() for found in re.findall(r'"input_hash": "([0-9a-f]{64})"', text)]
        self.assertCountEqual(hashes, [input_hash for _, input_hash in hashed])
        self.assertEqual(len(hashes), 8)
        self.assertEqual(len(set(hashes)), 8)  # no two checkpoints have the same inputs
        self.assertEqual(self._run(), (report, files))  # the same inputs give the same hashes
        names = self._digest_names(files)
        self.assertEqual(len(names), 5)
        self.assert_pinned([("report", report), *files.items(), ("hash inputs", [inputs for inputs, _ in hashed])],
                           {**self._masks(), **names, **dict.fromkeys(hashes, "<INPUT HASH>")})


if __name__ == "__main__":
    unittest.main()
