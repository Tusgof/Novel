"""Hash a stage's inputs and read back the checkpoints that still match them."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from novel_engine.paths import shared_prompts_dir
from novel_engine.types import LiteralDraft, LiteralSentencePair, QAFinding, QAReport, RefinedDraft


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _file_digest(path: Path) -> str:
    if not path.exists():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pipeline_prompt_digest(config: Any) -> str:
    names = ("literal_translation.md", "refinement.md", "qa_judge.md", "term_harvest.md")
    files = {name: _file_digest(shared_prompts_dir() / name) for name in names}
    files["lean_voice.md"] = _file_digest(config.workspace.system / "lean_voice.md")
    files["providers.yaml"] = _file_digest(config.workspace.system / "providers.yaml")
    files["config.yaml"] = _file_digest(config.config_path)
    files["style_profiles.yaml"] = _file_digest(config.workspace.system / "style_profiles.yaml")
    research_path = config.workspace.root / "RESEARCH_PROFILE.yaml"
    files["RESEARCH_PROFILE.yaml"] = _file_digest(research_path)
    return digest(files)


def glossary_digest(glossary: dict[str, Any]) -> str:
    entries = [entry.to_dict() for entry in glossary.values()]
    return digest(entries)


def checkpoint_input_hash(*, stage: str, source_hash: str, glossary_hash: str, prompt_hash: str, dependencies: dict[str, str] | None = None) -> str:
    return digest(
        {
            "stage": stage,
            "source_hash": source_hash,
            "glossary_hash": glossary_hash,
            "prompt_hash": prompt_hash,
            "dependencies": dependencies or {},
        }
    )


def read_matching_checkpoint(path: Path, expected_input_hash: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    if payload.get("input_hash") != expected_input_hash:
        return None
    return payload


def literal_from_dict(payload: dict[str, Any]) -> LiteralDraft:
    return LiteralDraft(
        block_id=str(payload.get("block_id", "")),
        chapter_id=str(payload.get("chapter_id", "")),
        sentence_pairs=tuple(LiteralSentencePair(**pair) for pair in payload.get("sentence_pairs", [])),
        source_text=str(payload.get("source_text", "")),
        provider=str(payload.get("provider", "")),
        metadata=dict(payload.get("metadata", {})),
    )


def refined_from_dict(payload: dict[str, Any]) -> RefinedDraft:
    return RefinedDraft(
        block_id=str(payload.get("block_id", "")),
        chapter_id=str(payload.get("chapter_id", "")),
        refined_text=str(payload.get("refined_text", "")),
        provider=str(payload.get("provider", "")),
        style_profile=str(payload.get("style_profile", "")),
        source_text=str(payload.get("source_text", "")),
        metadata=dict(payload.get("metadata", {})),
    )


def qa_from_dict(payload: dict[str, Any]) -> Any:
    return QAReport(
        block_id=str(payload.get("block_id", "")),
        chapter_id=str(payload.get("chapter_id", "")),
        passed=bool(payload.get("passed", False)),
        findings=tuple(QAFinding(**finding) for finding in payload.get("findings", [])),
        feedback=str(payload.get("feedback", "")),
        retry_count=int(payload.get("retry_count", 0)),
        judge_provider=str(payload.get("judge_provider", "")),
        metadata=dict(payload.get("metadata", {})),
    )
