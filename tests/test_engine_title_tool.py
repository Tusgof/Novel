"""Check that the chapter-title tool sends the old script's prompts and writes the same files."""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import importlib.util
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from novel_engine import title_tool
from novel_engine.config import load_app_config as new_load
from novel_engine.providers.base import ProviderRunner as NewRunner
from novel_engine.types import ProviderResponse as NewResponse
from novel_pipeline.config import load_app_config as old_load
from novel_pipeline.providers.base import ProviderRunner as OldRunner
from novel_pipeline.types import ProviderResponse as OldResponse
from tests.replay_fixture import write_glossary_term
from tests.support import ROOT


NOVEL_FOLDER = "Deep Sea Embers"
TERM = ("Lantern", "โคมไฟ")
# Every title here was written for the tests; none comes from a novel.
SOURCE_TITLES = {"ch001": "Chapter 1: The River", "ch002": "Chapter 2: The Lantern", "ch003": "Chapter 3: The Rain"}
LITERAL_TITLES = {"ch001": "บทที่ 1: แม่น้ำ", "ch002": "บทที่ 2: โคมไฟ", "ch003": "บทที่ 3: ฝน"}
REFINED_TITLES = {"ch001": "บทที่ 1: สายน้ำ", "ch002": "บทที่ 2: แสงโคมไฟ", "ch003": "บทที่ 3: สายฝน"}
ANSWERS = {"literal_translation": LITERAL_TITLES, "refinement": REFINED_TITLES}
FIXED_TIME = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def load_old_script():
    path = ROOT / NOVEL_FOLDER / "scripts/translate_chapter_titles.py"
    spec = importlib.util.spec_from_file_location("old_translate_chapter_titles", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


class TitleToolTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old_ws = write_workspace(root / "old")
        self.new_ws = write_workspace(root / "new")

    def run_tool(self, module, load, runner_cls, response_cls, novel_root, answers):
        """Return the requests sent, how the run ended and what it printed, with the workspace masked."""
        requests, printed = [], io.StringIO()

        def outcome(*result):
            return requests, result, printed.getvalue().replace(str(novel_root), "<root>")

        def answer(runner, request, **retry):
            requests.append((request.stage, request.provider, request.model, request.timeout_seconds, retry,
                             str(request.cwd).replace(str(novel_root), "<root>"), request.prompt))
            titles = [{"chapter_id": chapter_id, "thai_title": title}
                      for chapter_id, title in answers[request.stage].items()]
            return response_cls(provider=runner.spec.name, command=("fixture",), model=request.model,
                                stage=request.stage, stdout=json.dumps({"titles": titles}, ensure_ascii=False))

        with patch.object(runner_cls, "run_with_retry", answer), patch.object(module, "datetime") as clock, \
                contextlib.redirect_stdout(printed):
            clock.now.return_value = FIXED_TIME
            try:
                module.translate_chapter_titles(
                    config=load(novel_root / ".system/config.yaml"), chapter_ids=list(SOURCE_TITLES), run_id="fixture-run")
            except Exception as error:
                return outcome("error", type(error).__name__, str(error))
        return outcome("ok")

    def run_both(self, answers):
        old = self.run_tool(load_old_script(), old_load, OldRunner, OldResponse, self.old_ws, answers)
        new = self.run_tool(title_tool, new_load, NewRunner, NewResponse, self.new_ws, answers)
        return old, new

    def test_new_tool_matches_the_old_script(self):
        (old_requests, old_outcome, old_printed), (new_requests, new_outcome, new_printed) = self.run_both(ANSWERS)
        self.assertEqual(old_outcome, ("ok",))
        self.assertEqual(new_outcome, old_outcome)
        self.assertEqual([request[0] for request in old_requests], ["literal_translation", "refinement"])
        self.assertIn(TERM[1], old_requests[0][-1])
        self.assertEqual(new_requests, old_requests)
        self.assertEqual([request[-2] for request in new_requests], ["<root>", "<root>"])
        self.assertEqual(new_printed, old_printed)
        self.assertEqual(new_printed, "Translated titles: 3\nReport: <root>/06_Logs/title_translation_last.json\n")
        for chapter_id in SOURCE_TITLES:
            self.assertEqual(json.loads(read_title(self.old_ws, chapter_id))["thai_title"], REFINED_TITLES[chapter_id])
            self.assertEqual(read_title(self.new_ws, chapter_id), read_title(self.old_ws, chapter_id))
        report = "06_Logs/title_translation_last.json"
        self.assertEqual((self.new_ws / report).read_text(encoding="utf-8"),
                         (self.old_ws / report).read_text(encoding="utf-8"))

    def test_answer_that_drops_an_approved_term_fails_the_same_way(self):
        answers = {**ANSWERS, "refinement": {**REFINED_TITLES, "ch002": "บทที่ 2: ตะเกียง"}}
        (old_requests, old_outcome, old_printed), (new_requests, new_outcome, new_printed) = self.run_both(answers)
        self.assertEqual(old_outcome[:2], ("error", "ValueError"))
        self.assertIn("violates glossary", old_outcome[2])
        self.assertEqual(new_outcome, old_outcome)
        self.assertEqual(new_requests, old_requests)
        self.assertEqual((new_printed, old_printed), ("", ""))
        for novel_root in (self.old_ws, self.new_ws):
            self.assertEqual(list(novel_root.glob("04_Work/*/title.json")), [])


if __name__ == "__main__":
    unittest.main()
