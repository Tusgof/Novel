"""Resolve the title a finished chapter is published under."""

from __future__ import annotations

import json
import re
from pathlib import Path

from novel_engine.artifacts import chapter_dir
from novel_engine.glossary import load_glossary_index, select_non_overlapping_glossary_entries
from novel_engine.novel_rules import (
    _chapter_number_from_id,
    looks_like_hgd_english_title,
    looks_like_irs_english_title,
    normalize_hgd_chapter_title,
    uses_hgd_titles,
    uses_irs_titles,
    write_hgd_title_sidecar,
)
from novel_engine.types import AppConfig, ChapterSource


def resolve_chapter_output_title(
    config: AppConfig,
    chapter_id: str,
    chapter_source: ChapterSource | None,
) -> str:
    source_title = chapter_source.title if chapter_source else ""
    sidecar_path = chapter_dir(config.workspace.work, chapter_id) / "title.json"
    if sidecar_path.exists():
        try:
            data = json.loads(sidecar_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            data = {}
        thai_title = data.get("thai_title") if isinstance(data, dict) else None
        if isinstance(thai_title, str) and thai_title.strip():
            resolved_title = thai_title.strip()
            _validate_chapter_output_title_glossary(config, chapter_id, source_title, resolved_title)
            return resolved_title

    if uses_hgd_titles(config) and source_title:
        normalized_title = normalize_hgd_chapter_title(chapter_id, source_title)
        if normalized_title:
            _validate_chapter_output_title_glossary(config, chapter_id, source_title, normalized_title)
            write_hgd_title_sidecar(config, chapter_id, normalized_title)
            return normalized_title
        if looks_like_hgd_english_title(source_title):
            raise RuntimeError(
                f"Missing HGD Thai title mapping for {chapter_id}: {source_title}. "
                "Update HGD_TITLE_MAP before final assembly."
            )

    if uses_irs_titles(config) and looks_like_irs_english_title(source_title):
        raise RuntimeError(
            f"Missing IRS Thai title sidecar for {chapter_id}: {source_title}. "
            "Create 04_Work/<chapter>/title.json before final assembly."
        )

    if _requires_thai_title_sidecar(config, chapter_source):
        raise RuntimeError(
            f"Missing Thai title sidecar for {chapter_id}: {source_title}. "
            "Run scripts/translate_chapter_titles.py for this range before final assembly."
        )

    if source_title and not _contains_han(source_title):
        _validate_chapter_output_title_glossary(config, chapter_id, source_title, source_title)
        return source_title

    if source_title and _contains_han(source_title) and _has_named_chinese_chapter_title(source_title):
        raise RuntimeError(
            f"Missing translated chapter title sidecar for {chapter_id}. "
            "Run scripts/translate_chapter_titles.py for this range before final assembly."
        )

    chapter_number = _chapter_number_from_title(source_title) or _chapter_number_from_id(chapter_id)
    if chapter_number is not None:
        return f"บทที่ {chapter_number}"
    return chapter_id


def _validate_chapter_output_title_glossary(
    config: AppConfig,
    chapter_id: str,
    source_title: str,
    resolved_title: str,
) -> None:
    """Block title/H1 drift when a source title contains an approved glossary term."""
    if not source_title or not resolved_title:
        return
    glossary_dir = getattr(getattr(config, "workspace", None), "glossary_dir", None)
    if not glossary_dir:
        return
    glossary_path = Path(glossary_dir)
    if not glossary_path.exists():
        return
    glossary_index = load_glossary_index(glossary_path)
    missing: list[str] = []
    for entry in select_non_overlapping_glossary_entries(source_title, glossary_index.values()):
        if entry.thai_term not in resolved_title:
            missing.append(f"{entry.original_term} -> {entry.thai_term}")
    if missing:
        details = "; ".join(missing)
        raise RuntimeError(
            f"Chapter title violates approved glossary for {chapter_id}: {details}; got {resolved_title!r}"
        )


def _requires_thai_title_sidecar(config: AppConfig, chapter_source: ChapterSource | None) -> bool:
    if chapter_source is None or uses_hgd_titles(config):
        return False
    source_title = (chapter_source.title or "").strip()
    source_language = (chapter_source.source_language or getattr(config, "source_language", "")).lower()
    return source_language.startswith("en") and bool(re.search(r"[A-Za-z]", source_title))


def _contains_han(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text))


def _has_named_chinese_chapter_title(title: str) -> bool:
    match = re.search(r"第[零〇一二两三四五六七八九十百千\d]+章\s*(.+)$", title or "")
    if not match:
        return False
    remainder = match.group(1).strip()
    return bool(re.search(r"[\u3400-\u9fff]", remainder))


def _chapter_number_from_title(title: str) -> int | None:
    match = re.search(r"第([零〇一二两三四五六七八九十百千\d]+)章", title or "")
    if not match:
        return None
    raw = match.group(1)
    if raw.isdigit():
        return int(raw)
    return _parse_chinese_integer(raw)


def _parse_chinese_integer(raw: str) -> int | None:
    digits = {
        "零": 0,
        "〇": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }
    if raw in digits:
        return digits[raw]
    if "百" in raw:
        left, _, right = raw.partition("百")
        hundreds = digits.get(left, 1 if left == "" else None)
        if hundreds is None:
            return None
        tail = _parse_chinese_integer(right) if right else 0
        return hundreds * 100 + (tail or 0)
    if "十" in raw:
        left, _, right = raw.partition("十")
        tens = digits.get(left, 1 if left == "" else None)
        ones = digits.get(right, 0 if right == "" else None)
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    total = 0
    for char in raw:
        if char not in digits:
            return None
        total = total * 10 + digits[char]
    return total
