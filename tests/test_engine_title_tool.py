"""Check that the chapter-title tool sends the old script's prompts and writes the same files."""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

from novel_engine import cli, title_tool
from novel_engine.config import load_app_config
from novel_engine.providers.base import ProviderRunner
from novel_engine.types import GlossaryEntry, ProviderResponse, ProviderSpec, StageRouting
from tests.replay_fixture import write_glossary_term
from tests.support import PinnedTestCase, ROOT, routed_models, setting_masks


NOVEL_FOLDER = "Deep Sea Embers"
TERM = ("Lantern", "โคมไฟ")
# Every title here was written for the tests; none comes from a novel.
SOURCE_TITLES = {"ch001": "Chapter 1: The River", "ch002": "Chapter 2: The Lantern", "ch003": "Chapter 3: The Rain"}
LITERAL_TITLES = {"ch001": "บทที่ 1: แม่น้ำ", "ch002": "บทที่ 2: โคมไฟ", "ch003": "บทที่ 3: ฝน"}
REFINED_TITLES = {"ch001": "บทที่ 1: สายน้ำ", "ch002": "บทที่ 2: แสงโคมไฟ", "ch003": "บทที่ 3: สายฝน"}
ANSWERS = {"literal_translation": LITERAL_TITLES, "refinement": REFINED_TITLES}
FIXED_TIME = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def write_workspace(root: Path) -> Path:
    novel_root = root / NOVEL_FOLDER
    for folder in (".system", "prompts"):
        shutil.copytree(ROOT / NOVEL_FOLDER / folder, novel_root / folder)
    # Config loading looks for the provider helpers beside the novel folder.
    shutil.copytree(ROOT / "scripts", root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    for folder in ("01_Glossary", "06_Logs"):
        (novel_root / folder).mkdir()
    write_glossary_term(novel_root / "01_Glossary", *TERM)
    for chapter_id, title in SOURCE_TITLES.items():
        source = novel_root / "03_Raw" / chapter_id / "source.json"
        source.parent.mkdir(parents=True)
        source.write_text(json.dumps({"title": title}), encoding="utf-8")
    return novel_root


def read_title(novel_root: Path, chapter_id: str) -> str:
    return (novel_root / "04_Work" / chapter_id / "title.json").read_text(encoding="utf-8")


class TitleToolTests(PinnedTestCase):
    def setUp(self):
        self.novel_root = write_workspace(Path(self.enterContext(tempfile.TemporaryDirectory())).resolve())
        self.config = load_app_config(self.novel_root / ".system/config.yaml")
        self.masks = {**setting_masks(self.config), str(self.novel_root): "<ROOT>"}

    def run_tool(self, answers):
        """Return the request of each stage, how the run ended and what it printed, with the workspace masked."""
        requests, settings, printed = [], [], io.StringIO()

        def outcome(*result):
            # The novel's settings decide the models, the limits and how many routes repeat a refused request.
            expected = []
            for stage in ANSWERS:
                routing = self.config.stage_routing_for(stage)
                limits = {"max_attempts": routing.retry_max_attempts,
                          "retry_delay_seconds": routing.retry_initial_delay_seconds,
                          "retry_backoff_multiplier": routing.retry_backoff_multiplier,
                          "retry_failure_kinds": routing.retry_failure_kinds}
                refused = result[0] == "error" and stage == "refinement"
                expected += [(stage, model, routing.timeout_seconds, limits)
                             for model in routed_models(self.config, stage)[:None if refused else 1]]
            self.assertEqual(settings, expected)
            by_stage = {request["stage"]: request for request in requests}
            self.assertEqual(requests, [by_stage[stage] for stage, *_ in settings])
            return list(by_stage.values()), result, printed.getvalue().replace(str(self.novel_root), "<ROOT>")

        def answer(runner, request, **retry):
            settings.append((request.stage, request.model, request.timeout_seconds, retry))
            requests.append({"stage": request.stage, "provider": request.provider, "cwd": str(request.cwd),
                             "prompt": request.prompt})
            titles = [{"chapter_id": chapter_id, "thai_title": title}
                      for chapter_id, title in answers[request.stage].items()]
            return ProviderResponse(provider=runner.spec.name, command=("fixture",), model=request.model,
                                    stage=request.stage, stdout=json.dumps({"titles": titles}, ensure_ascii=False))

        with patch.object(ProviderRunner, "run_with_retry", answer), patch.object(title_tool, "datetime") as clock, \
                contextlib.redirect_stdout(printed):
            clock.now.return_value = FIXED_TIME
            try:
                title_tool.translate_chapter_titles(
                    config=self.config, chapter_ids=list(SOURCE_TITLES), run_id="fixture-run")
            except Exception as error:
                return outcome("error", type(error).__name__, str(error))
        return outcome("ok")

    def test_new_tool_matches_the_old_script(self):
        requests, outcome, printed = self.run_tool(ANSWERS)
        self.assertEqual(outcome, ("ok",))
        self.assertEqual([request["stage"] for request in requests], ["literal_translation", "refinement"])
        self.assertIn(TERM[1], requests[0]["prompt"])
        self.assertEqual([request["cwd"] for request in requests], [str(self.novel_root)] * 2)
        self.assertEqual(printed, "Translated titles: 3\nReport: <ROOT>/06_Logs/title_translation_last.json\n")
        files = {chapter_id: read_title(self.novel_root, chapter_id) for chapter_id in SOURCE_TITLES}
        files["report"] = (self.novel_root / "06_Logs/title_translation_last.json").read_text(encoding="utf-8")
        for name, text in files.items():
            written = json.loads(text)
            self.assertEqual([written["literal_model"], written["refine_model"]],
                             [self.config.stage_routing_for(stage).model for stage in ANSWERS])
            if name != "report":
                self.assertEqual(written["thai_title"], REFINED_TITLES[name])
        self.assert_pinned([("requests", requests), ("outcome", outcome), ("printed", printed), *files.items()], self.masks)

    def test_answer_that_drops_an_approved_term_fails_the_same_way(self):
        answers = {**ANSWERS, "refinement": {**REFINED_TITLES, "ch002": "บทที่ 2: ตะเกียง"}}
        requests, outcome, printed = self.run_tool(answers)
        self.assertEqual(outcome[:2], ("error", "ValueError"))
        self.assertIn("violates glossary", outcome[2])
        self.assertEqual(printed, "")
        self.assertEqual(list(self.novel_root.glob("04_Work/*/title.json")), [])
        self.assert_pinned([("requests", requests), ("outcome", outcome)], self.masks)

    def test_report_is_written_when_the_logs_folder_does_not_exist(self):
        (self.novel_root / "06_Logs").rmdir()

        def answer(runner, request, **retry):
            titles = [{"chapter_id": chapter_id, "thai_title": title}
                      for chapter_id, title in ANSWERS[request.stage].items()]
            return ProviderResponse(provider=runner.spec.name, command=("fixture",), model=request.model,
                                    stage=request.stage, stdout=json.dumps({"titles": titles}, ensure_ascii=False))

        with patch.object(ProviderRunner, "run_with_retry", answer), patch.object(cli, "configure_logging"), \
                contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["--config", str(self.novel_root / ".system/config.yaml"),
                             "translate-titles", "--range", "ch001-ch003"])
        self.assertEqual(code, 0)
        report = json.loads((self.novel_root / "06_Logs/title_translation_last.json").read_text(encoding="utf-8"))
        self.assertEqual(report["chapter_ids"], list(SOURCE_TITLES))


class TitleToolPartTests(unittest.TestCase):
    def test_title_validation_enforces_mandatory_glossary_terms(self):
        required = [{"original_term": "失乡号", "thai_term": "เรือผู้ไร้บ้าน", "category": "vessel"}]
        title_tool._validate_title("ch002", "บทที่ 2: กัปตันแห่งเรือผู้ไร้บ้าน", required_terms=required)
        with self.assertRaises(ValueError) as caught:
            title_tool._validate_title("ch002", "บทที่ 2: กัปตันเรือสูญถิ่น", required_terms=required)
        self.assertIn("violates glossary", str(caught.exception))

    def test_title_glossary_requirements_prefer_longest_overlapping_source_term(self):
        entries = [
            GlossaryEntry(original_term="紀元", thai_term="ยุคสมัย", category="term", status="approved"),
            GlossaryEntry(original_term="長生紀元", thai_term="ยุคอมตะ", category="title", status="approved"),
            GlossaryEntry(original_term="瘋子", thai_term="ผู้คลั่ง", category="term", status="approved"),
        ]

        required = title_tool._required_terms_for_title("第2307章 夢的恐怖，長生紀元的瘋子！", entries)

        self.assertEqual([item["original_term"] for item in required], ["長生紀元", "瘋子"])

    def test_title_provider_uses_configured_fallback_after_primary_failure(self):
        config = Mock()
        config.workspace.root = Path(".")
        config.stage_routing_for.return_value = StageRouting(
            stage="refinement",
            provider="openrouter",
            model="primary-model",
            timeout_seconds=30,
            retry_max_attempts=1,
            retry_initial_delay_seconds=0,
            retry_backoff_multiplier=1,
            retry_failure_kinds=("nonzero_exit",),
        )
        fallback = ProviderSpec(name="gemini", executable=("gemini",))
        config.provider_for_stage.return_value = ProviderSpec(name="openrouter", executable=("openrouter",))
        config.fallback_routes_for_stage.return_value = ((fallback, "fallback-model"),)
        prompt_store = Mock()
        prompt_store.render.return_value = "title prompt"
        primary_response = ProviderResponse(
            provider="openrouter", command=("openrouter",), stdout="", stderr="empty assistant message", returncode=1,
            model="primary-model", stage="refinement")
        fallback_response = ProviderResponse(
            provider="gemini", command=("gemini",), model="fallback-model", stage="refinement",
            stdout=json.dumps({"titles": [{"chapter_id": "ch001", "thai_title": "บทที่ 1: ผู้เป็นอมตะ"}]},
                              ensure_ascii=False))

        with patch.object(title_tool, "PromptStore", return_value=prompt_store), patch.object(
            ProviderRunner, "run_with_retry", side_effect=[primary_response, fallback_response]
        ) as run:
            result, provider, model = title_tool._run_title_provider(
                config=config,
                prompt_name="title_refinement",
                stage="refinement",
                payload={"titles": [{"chapter_id": "ch001", "mandatory_glossary_terms": []}]},
                glossary_text="none",
            )

        self.assertEqual(result, {"ch001": "บทที่ 1: ผู้เป็นอมตะ"})
        self.assertEqual((provider, model), ("gemini", "fallback-model"))
        self.assertEqual(run.call_count, 2)


if __name__ == "__main__":
    unittest.main()
