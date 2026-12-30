from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

import yaml

from novel_engine.types import GlossaryEntry

FRONTMATTER_FIELDS = {
    "type": "glossary-term",
    "status": "proposed",
    "aliases": [],
    "related": [],
    "source_language": "",
    "description": "",
    "notes": "",
}


def is_unambiguous_rejected_variant(variant: str, thai_term: str) -> bool:
    """Return whether plain substring matching can distinguish the variant."""
    variant = str(variant).strip()
    thai_term = str(thai_term).strip()
    return bool(
        variant
        and thai_term
        and variant != thai_term
        and variant not in thai_term
        and thai_term not in variant
    )


def _source_term_spans(text: str, term: str) -> list[tuple[int, int]]:
    term = str(term).strip()
    if not term:
        return []
    if re.search(r"[A-Za-z]", term):
        pattern = rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])"
    else:
        pattern = re.escape(term)
    return [match.span() for match in re.finditer(pattern, text)]


def select_non_overlapping_glossary_entries(
    text: str,
    entries: Iterable[GlossaryEntry],
) -> list[GlossaryEntry]:
    """Select approved entries while ignoring shorter terms nested in longer ones."""
    candidates: list[tuple[int, str, GlossaryEntry, list[tuple[int, int]]]] = []
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        if entry.status.strip().lower() != "approved" or not entry.thai_term:
            continue
        marker = (entry.original_term, entry.thai_term)
        if marker in seen:
            continue
        seen.add(marker)
        spans: list[tuple[int, int]] = []
        for source_key in (entry.original_term, *entry.aliases):
            spans.extend(_source_term_spans(text, source_key))
        if spans:
            candidates.append((max(end - start for start, end in spans), entry.original_term, entry, spans))

    selected: list[GlossaryEntry] = []
    occupied: list[tuple[int, int, int]] = []
    for _max_length, _original_term, entry, spans in sorted(candidates, key=lambda item: (-item[0], item[1])):
        if all(
            any(
                occupied_start <= start
                and end <= occupied_end
                and occupied_length > end - start
                for occupied_start, occupied_end, occupied_length in occupied
            )
            for start, end in spans
        ):
            continue
        selected.append(entry)
        occupied.extend((start, end, end - start) for start, end in spans)
    return selected


def load_glossary_index(glossary_dir: Path) -> dict[str, GlossaryEntry]:
    glossary_dir.mkdir(parents=True, exist_ok=True)
    index: dict[str, GlossaryEntry] = {}
    for path in sorted(glossary_dir.glob("*.md")):
        entry = parse_glossary_note(path)
        if entry is None:
            continue
        index[entry.original_term] = entry
        for alias in entry.aliases:
            index[alias] = entry
    return index


def parse_glossary_note(path: Path) -> GlossaryEntry | None:
    raw = path.read_text(encoding="utf-8").lstrip("\ufeff")
    if not raw.startswith("---"):
        return None
    _, frontmatter_text, body = raw.split("---", 2)
    frontmatter = yaml.safe_load(frontmatter_text) or {}
    original_term = str(frontmatter.get("original_term", "")).strip()
    if not original_term:
        return None
    return GlossaryEntry(
        original_term=original_term,
        thai_term=str(frontmatter.get("thai_term", "")).strip(),
        category=str(frontmatter.get("category", "")).strip() or "term",
        status=str(frontmatter.get("status", "proposed")).strip(),
        aliases=tuple(str(item) for item in frontmatter.get("aliases", []) or []),
        rejected_variants=tuple(str(item) for item in frontmatter.get("rejected_variants", []) or []),
        description=str(frontmatter.get("description", "")).strip(),
        related=tuple(str(item) for item in frontmatter.get("related", []) or []),
        source_language=str(frontmatter.get("source_language", "")).strip(),
        notes=body.strip(),
        metadata={"path": str(path.resolve())},
    )
