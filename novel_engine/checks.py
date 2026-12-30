"""Remove leaked source-script annotations and check the formatted text."""

from __future__ import annotations

import re


_SOURCE_SCRIPT_BRACKET_RE = re.compile(r"\s*[\[［【]\s*[\u3400-\u9fff][^\]］】\n]{0,80}[\]］】]")
_SOURCE_SCRIPT_PAREN_RE = re.compile(r"\s*[\(（]\s*[\u3400-\u9fff][^\)）\n]{0,80}[\)）]")
_SOURCE_SCRIPT_BOOK_TITLE_RE = re.compile(r"\s*《[\u3400-\u9fff][^》\n]{0,80}》")


def apply_source_script_annotation_repairs(text: str) -> tuple[str, list[dict[str, str]]]:
    """Remove leaked source-script annotations after the Thai wording exists."""
    repairs: list[dict[str, str]] = []
    updated = text
    for label, pattern in (
        ("square_bracket_cjk", _SOURCE_SCRIPT_BRACKET_RE),
        ("paren_cjk", _SOURCE_SCRIPT_PAREN_RE),
        ("book_title_cjk", _SOURCE_SCRIPT_BOOK_TITLE_RE),
    ):
        updated, count = pattern.subn("", updated)
        if count:
            repairs.append({"type": label, "count": str(count)})
    return updated, repairs


_FORMATTING_PROVIDER_META_MARKERS = (
    "quota",
    "rate limit",
    "429",
    "capacity",
    "provider",
    "traceback",
    "exception",
    "stderr",
    "stdout",
    "gemini",
    "claude",
    "qwen",
)
_FORMATTING_HAN_RE = re.compile(r"[\u4e00-\u9fff]")


def _format_content_signature(text: str) -> str:
    normalized = text.lower()
    normalized = re.sub(r"[\s\"'“”‘’\[\]\(\)（）*_`~.,!?;:，。！？；：…\-]+", "", normalized)
    return normalized


def validate_formatted_text(text: str, source_text: str | None = None) -> list[str]:
    issues: list[str] = []
    lowered = text.lower()
    for marker in _FORMATTING_PROVIDER_META_MARKERS:
        if marker in lowered:
            issues.append(f"provider/meta marker: {marker}")
    if _FORMATTING_HAN_RE.search(text):
        issues.append("Han Chinese characters present")
    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.strip() in {'"', "“", "”"}:
            issues.append(f"quote-only line {line_number}")
    if source_text is not None:
        source_signature = _format_content_signature(source_text)
        output_signature = _format_content_signature(text)
        if source_signature and output_signature != source_signature:
            issues.append("formatted text content changed")
    return issues
