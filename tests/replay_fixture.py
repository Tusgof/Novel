"""Build a small repository holding one recorded run of invented chapters."""

from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import shutil
from unittest.mock import patch

from novel_engine.replay.engines import EngineHandle
from novel_engine.replay.reference import write_json
from tests.support import ROOT


NOVEL_FOLDER = "One Hit Kill Swordmaster"
RUN_ID = "fixture-run"
# Every sentence here was written for the tests; none comes from a novel.
CHAPTERS = {
    "ch001": {
        "title": "Chapter 1: The Lamp",
        "thai_title": "บทที่ 1: ตะเกียง",
        "source": "The keeper lit a lantern.\n\nHe walked down to the river.",
        "thai": "คนเฝ้าจุดโคม\n\nเขาเดินลงไปที่แม่น้ำ",
        "qa": "PASS: Exact source preserved.",
    },
    "ch002": {
        "title": "Chapter 2: The Rain",
        "thai_title": "บทที่ 2: สายฝน",
        "source": "Rain fell on the roof.\n\nThe keeper closed the window.",
        "thai": "ฝนตกบนหลังคา\n\nคนเฝ้าปิดหน้าต่าง",
        "qa": "FAIL: meaning changed.",
    },
}


@dataclass
class FixtureRun:
    data_root: Path
    novel_folder: str
    novel_id: str
    run_id: str
    chapter_ids: list[str]


def write_glossary_term(glossary_dir: Path, original: str, thai: str) -> None:
    (glossary_dir / f"{original}.md").write_text(
        f"---\ntype: glossary-term\noriginal_term: {original}\nthai_term: {thai}\n"
        "category: term\nstatus: approved\n---\n",
        encoding="utf-8",
    )


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def add_second_novel(fixture: FixtureRun) -> str:
    """Register a copy of the recorded novel under another folder, and return its id."""
    folder, novel_id = "Second Novel", "second-novel"
    shutil.copytree(fixture.data_root / fixture.novel_folder, fixture.data_root / folder)
    _write_json(fixture.data_root / "00_Config/novel_registry.json", {"novels": [
        {"slug": fixture.novel_id, "folder": fixture.novel_folder}, {"slug": novel_id, "folder": folder}]})
    return novel_id


def mark_built_by(reference_dir: Path, engine_name: str) -> None:
    """Make every entry of the reference set, one left aside included, say that the engine built it."""
    for path in reference_dir.rglob("chapter.json"):
        write_json(path, {**json.loads(path.read_text(encoding="utf-8")), "engine": engine_name})


def scripted_run(engine: EngineHandle, *, truncated_stage: str | None = None, harvest: str = "[]"):
    """Return a stand-in for ProviderRunner.run that answers from CHAPTERS and records the call.

    The first answer for ``truncated_stage`` is cut short and reported as such.
    """
    pending_truncation = {truncated_stage} - {None}

    def run(self, request, *, check=False):
        chapter = CHAPTERS[json.loads(os.environ["NOVEL_PIPELINE_TRACE_CONTEXT"])["chapter_id"]]
        stdout = {"literal_translation": chapter["thai"], "refinement": chapter["thai"],
                  "qa_judge": chapter["qa"], "term_harvest": harvest}[request.stage]
        usage = {}
        if request.stage in pending_truncation:
            pending_truncation.remove(request.stage)
            stdout = stdout[: len(stdout) // 2]
            usage = {"usage": {"completion_tokens": 9}, "finish_reason": "length"}
        response = engine.response_cls(
            provider=self.spec.name, command=("fixture",), stdout=stdout,
            model=request.model or self.spec.default_model, stage=request.stage, usage=usage)
        engine.providers_module.write_provider_trace(trace_dir=None, request=request, response=response)
        return response

    return run


def write_fixture_novel(root: Path) -> str:
    """Write a repository holding the invented chapters, not yet translated, and return the novel's id."""
    novel_root = root / NOVEL_FOLDER
    shutil.copytree(ROOT / NOVEL_FOLDER / ".system", novel_root / ".system")
    for folder in ("00_Config", "prompts/lean"):
        shutil.copytree(ROOT / folder, root / folder)
    (root / "scripts").mkdir()
    for script in ROOT.glob("scripts/*.py"):
        shutil.copy2(script, root / "scripts")
    (novel_root / "01_Glossary").mkdir()
    write_glossary_term(novel_root / "01_Glossary", "keeper", "คนเฝ้า")

    registry = json.loads((root / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
    novel_id = next(novel["slug"] for novel in registry["novels"] if novel["folder"] == NOVEL_FOLDER)
    for chapter_id, chapter in CHAPTERS.items():
        _write_json(novel_root / "03_Raw" / chapter_id / "source.json", {
            "novel_id": novel_id, "chapter_id": chapter_id, "title": chapter["title"],
            "source_language": "en", "raw_text": chapter["source"]})
        _write_json(novel_root / "04_Work" / chapter_id / "title.json", {"thai_title": chapter["thai_title"]})
    return novel_id


def build_recorded_fixture(root: Path, engine: EngineHandle, *, truncated_stage: str | None = None) -> FixtureRun:
    root = root.resolve()
    novel_root = root / NOVEL_FOLDER
    novel_id = write_fixture_novel(root)
    argv = ["--config", str(novel_root / ".system/config.yaml"), "--chapters", ",".join(CHAPTERS), "--run-id", RUN_ID]
    with patch.dict(os.environ), patch.object(
        engine.runner_cls, "run", scripted_run(engine, truncated_stage=truncated_stage)
    ), patch.object(engine.shared_root_owner, engine.shared_root_attr, root), redirect_stdout(io.StringIO()):
        engine.main(argv)

    report = json.loads(
        (novel_root / "04_Work/_lean_runs" / RUN_ID / "lean_run_report.json").read_text(encoding="utf-8"))
    statuses = {result["chapter_id"]: result["status"] for result in report["chapters"]}
    if statuses != {"ch001": "promoted", "ch002": "quarantined"}:
        raise AssertionError(f"The fixture run did not go as scripted: {statuses} {report['error']}")
    return FixtureRun(data_root=root, novel_folder=NOVEL_FOLDER, novel_id=novel_id, run_id=RUN_ID,
                      chapter_ids=list(CHAPTERS))
