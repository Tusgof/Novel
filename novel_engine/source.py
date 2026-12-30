"""Load a fetched chapter and split it into translation blocks."""

from __future__ import annotations

import json

from novel_engine.files import read_text_if_exists
from novel_engine.text_utils import split_blocks
from novel_engine.types import AppConfig, ChapterSource, TextBlock


def load_chapter_source_and_blocks(config: AppConfig, chapter_id: str) -> tuple[ChapterSource, list[TextBlock]]:
    source_path = config.workspace.raw / chapter_id / "source.json"
    raw_text = read_text_if_exists(source_path)
    if raw_text is None:
        raise ValueError(f"No fetched source found at {source_path}. Run fetch or run first.")
    raw_source = json.loads(raw_text)
    chapter_source = ChapterSource(
        novel_id=raw_source.get("novel_id", config.novel_id),
        chapter_id=raw_source.get("chapter_id", chapter_id),
        title=raw_source.get("title", ""),
        source_language=raw_source.get("source_language", config.source_language),
        raw_text=raw_source.get("raw_text", ""),
    )
    blocks = split_blocks(
        chapter_id=chapter_id,
        text=chapter_source.raw_text,
        source_language=config.source_language,
        zh_limit=config.chunking.chinese_character_limit,
        non_zh_limit=config.chunking.non_chinese_word_limit,
    )
    return chapter_source, blocks
