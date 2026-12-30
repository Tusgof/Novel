"""Project approved glossary terms into the source and harvest new candidates."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from novel_engine.glossary import select_non_overlapping_glossary_entries
from novel_engine.paths import shared_prompts_dir
from novel_engine.prompts import PromptStore
from novel_engine.providers.base import ProviderExecutionError, ProviderRunner, ensure_provider_response
from novel_engine.run.routes import set_trace_context
from novel_engine.types import GlossaryEntry, ProviderRequest, TextBlock


def chapter_glossary_subset(block: TextBlock, glossary: dict[str, Any]) -> list[Any]:
    return select_non_overlapping_glossary_entries(block.source_text, glossary.values())


def _source_term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term)
    if re.search(r"[A-Za-z]", term):
        return re.compile(rf"(?<![A-Za-z]){escaped}(?![A-Za-z])")
    return re.compile(escaped)


def project_glossary_terms(
    source_text: str,
    entries: list[GlossaryEntry],
) -> tuple[str, list[dict[str, str]]]:
    """Project approved glossary terms into a source copy for the literal call."""
    projected = source_text
    replacements: list[dict[str, str]] = []
    terms: list[tuple[int, str, str]] = []
    for entry in entries:
        if entry.status.strip().lower() != "approved" or not entry.thai_term:
            continue
        for source_term in {entry.original_term, *entry.aliases}:
            source_term = source_term.strip()
            if source_term:
                terms.append((len(source_term), source_term, entry.thai_term))

    for _length, source_term, thai_term in sorted(set(terms), reverse=True):
        projected, count = _source_term_pattern(source_term).subn(thai_term, projected)
        if count:
            replacements.append(
                {
                    "source_term": source_term,
                    "thai_term": thai_term,
                    "occurrences": str(count),
                }
            )
    return projected, replacements


def harvest_candidates(
    *,
    config: Any,
    chapter_id: str,
    source_text: str,
    final_text: str,
    run_id: str,
    trace_dir: Path,
) -> list[dict[str, Any]]:
    routing = config.stage_routing_for("term_extraction")
    prompt_store = PromptStore(shared_prompts_dir())
    prompt = prompt_store.render(
        "term_harvest",
        source_text=source_text,
        final_translation=final_text,
    )
    set_trace_context(run_id=run_id, chapter_id=chapter_id, stage="term_harvest")
    routes = [(config.provider_for_stage("term_extraction"), routing.model)]
    routes.extend(config.fallback_routes_for_stage("term_extraction"))
    for index, (spec, model) in enumerate(routes):
        try:
            runner = ProviderRunner(spec)
            response = runner.run_with_retry(
                ProviderRequest(
                    prompt=prompt, provider=spec.name, stage="term_harvest",
                    model=model, timeout_seconds=routing.timeout_seconds,
                ),
                max_attempts=routing.retry_max_attempts,
                retry_delay_seconds=routing.retry_initial_delay_seconds,
                retry_backoff_multiplier=routing.retry_backoff_multiplier,
                retry_failure_kinds=routing.retry_failure_kinds,
            )
            ensure_provider_response(response)
            text = response.stdout.strip()
            fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.I | re.S)
            if fenced:
                text = fenced.group(1).strip()
            payload = json.loads(text)
            if not isinstance(payload, list):
                raise ValueError("term_harvest must return a JSON array")
            break
        except (ProviderExecutionError, ValueError):
            if index == len(routes) - 1:
                raise
    candidates: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        original = str(item.get("original_term", "")).strip()
        thai = str(item.get("observed_thai", "")).strip()
        if not original or not thai or original not in source_text or thai not in final_text:
            continue
        candidates.append(
            {
                "original_term": original,
                "observed_thai": thai,
                "category": str(item.get("category", "term")).strip() or "term",
                "evidence": str(item.get("evidence", "")).strip(),
                "confidence": str(item.get("confidence", "unknown")).strip(),
                "status": "proposed",
                "chapter_id": chapter_id,
            }
        )
    return candidates


def review_proposed_candidates(
    *,
    candidates: list[dict[str, Any]],
    source_text: str,
    final_text: str,
) -> dict[str, Any]:
    """Run a cheap evidence review before candidates enter the proposal queue."""
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: dict[str, str] = {}
    for candidate in candidates:
        original = str(candidate.get("original_term", "")).strip()
        thai = str(candidate.get("observed_thai", "")).strip()
        reason = ""
        if len(original) < 2 or "\n" in original or "\n" in thai:
            reason = "invalid_term_shape"
        elif original not in source_text:
            reason = "source_evidence_missing"
        elif thai not in final_text:
            reason = "final_thai_evidence_missing"
        elif original.lower() in {"chapter", "author", "note", "system", "level"}:
            reason = "generic_noise"
        elif original == thai or original in thai:
            reason = "unchanged_source_term"
        elif original in seen and seen[original] != thai:
            reason = "conflicting_candidate_mapping"
        if reason:
            rejected.append({**candidate, "review_status": "rejected", "review_reason": reason})
        else:
            accepted.append({**candidate, "review_status": "accepted_for_proposal"})
            seen[original] = thai
    return {
        "review": "deterministic_source_and_final_evidence",
        "accepted": accepted,
        "rejected": rejected,
        "promoted_to_glossary": 0,
    }


def promote_reviewed_candidates(
    *,
    review: dict[str, Any],
    glossary: dict[str, GlossaryEntry],
) -> tuple[list[GlossaryEntry], list[dict[str, Any]]]:
    """Promote only high-confidence, non-conflicting terms into experiment memory."""
    promoted: list[GlossaryEntry] = []
    decisions: list[dict[str, Any]] = []
    candidates = review.get("accepted", [])
    grouped: dict[str, set[str]] = {}
    for candidate in candidates:
        grouped.setdefault(str(candidate.get("original_term", "")).strip(), set()).add(
            str(candidate.get("observed_thai", "")).strip()
        )
    for candidate in candidates:
        original = str(candidate.get("original_term", "")).strip()
        thai = str(candidate.get("observed_thai", "")).strip()
        reason = ""
        existing = glossary.get(original)
        if str(candidate.get("confidence", "")).strip().lower() != "high":
            reason = "confidence_not_high"
        elif len(grouped.get(original, set())) != 1:
            reason = "conflicting_candidate_mapping"
        elif existing and existing.thai_term != thai:
            reason = "conflicts_with_existing_glossary"
        elif existing:
            reason = "already_in_experiment_glossary"
        if reason:
            decisions.append({**candidate, "promotion_status": "not_promoted", "promotion_reason": reason})
            continue
        entry = GlossaryEntry(
            original_term=original,
            thai_term=thai,
            category=str(candidate.get("category", "term")) or "term",
            status="approved",
            source_language="en",
            notes="Experiment-only approval from source/final evidence review.",
            metadata={"experiment_only": True, "first_seen_chapter": candidate.get("chapter_id", "")},
        )
        glossary[original] = entry
        promoted.append(entry)
        decisions.append({**candidate, "promotion_status": "promoted_experiment_only"})
    return promoted, decisions
