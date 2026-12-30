"""Run each provider stage through its configured route and fallbacks."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from novel_engine.paths import shared_prompts_dir
from novel_engine.prompts import PromptStore
from novel_engine.providers.base import ProviderExecutionError, ProviderOutputError, ProviderRunner
from novel_engine.stages.qa import run_qa_stage
from novel_engine.stages.refine import run_refine_stage
from novel_engine.stages.translate import run_literal_translation_stage
from novel_engine.types import LiteralDraft, RefinedDraft, TextBlock


class ChapterQualityError(RuntimeError):
    """An unsafe chapter candidate that may be recovered without stopping others."""


def set_trace_context(*, run_id: str, chapter_id: str, stage: str, block_id: str = "") -> None:
    os.environ["NOVEL_PIPELINE_TRACE_CONTEXT"] = json.dumps(
        {
            "run_id": run_id,
            "chapter_id": chapter_id,
            "stage": stage,
            "block_id": block_id,
            "experiment_arm": "lean",
        },
        ensure_ascii=False,
    )


def run_literal(config: Any, block: TextBlock) -> LiteralDraft:
    routing = config.stage_routing_for("literal_translation")
    routes = [(config.provider_for_stage("literal_translation"), routing.model)]
    routes.extend(config.fallback_routes_for_stage("literal_translation"))
    failures: list[str] = []
    for index, (spec, model) in enumerate(routes):
        try:
            draft = run_literal_translation_stage(
                config=config, block=block, glossary_subset=[],
                provider_runner=ProviderRunner(spec), model=model,
                prompt_store=PromptStore(shared_prompts_dir()),
            )
            draft.metadata["literal_route_index"] = index
            draft.metadata["literal_primary_failures"] = failures
            return draft
        except (ProviderExecutionError, RuntimeError) as exc:
            failures.append(f"{spec.name}: {exc}")
            if index == len(routes) - 1:
                raise
    raise RuntimeError("Literal translation route list was empty.")


def run_refinement(
    *,
    config: Any,
    block: TextBlock,
    literal_draft: LiteralDraft,
    glossary_subset: list[Any],
    style_profile_key: str,
    output_title: str = "",
) -> Any:
    """Run refinement through the configured primary and fallback routes."""
    routing = config.stage_routing_for("refinement")
    routes = [(config.provider_for_stage("refinement"), routing.model)]
    routes.extend(config.fallback_routes_for_stage("refinement"))
    failures: list[str] = []
    for index, (provider_spec, model) in enumerate(routes):
        try:
            draft = run_refine_stage(
                config=config,
                block=block,
                literal_draft=literal_draft,
                glossary_subset=glossary_subset,
                style_profile_key=style_profile_key,
                provider_runner=ProviderRunner(provider_spec),
                model=model,
                retry_feedback=(
                    f"Previous refinement route failed: {failures[-1]}. Preserve every source passage."
                    if failures
                    else ""
                ),
                prompt_store=PromptStore(shared_prompts_dir()),
                style_instructions=(config.workspace.system / "lean_voice.md").read_text(encoding="utf-8"),
                output_title=output_title,
            )
            if "[...]" in draft.refined_text or "[…]" in draft.refined_text:
                raise ChapterQualityError("Refinement returned an omission placeholder.")
            draft.metadata["refinement_route_index"] = index
            draft.metadata["refinement_fallback_used"] = index > 0
            if failures:
                draft.metadata["refinement_primary_failures"] = failures
            return draft
        except Exception as exc:
            failures.append(f"{provider_spec.name}: {exc}")
            if index == len(routes) - 1:
                raise
    raise RuntimeError("Refinement route list was empty.")


def run_qa(
    *,
    config: Any,
    block: TextBlock,
    literal_draft: LiteralDraft,
    refined_draft: RefinedDraft,
    glossary_subset: list[Any],
    style_profile_key: str,
) -> Any:
    """Run experiment QA through the configured route, including fallbacks."""
    routing = config.stage_routing_for("qa_judge")
    routes = [(config.provider_for_stage("qa_judge"), routing.model)]
    routes.extend(config.fallback_routes_for_stage("qa_judge"))
    failures: list[str] = []
    previous_judge_feedback = ""
    for index, (provider_spec, model) in enumerate(routes):
        try:
            report = run_qa_stage(
                config=config,
                block=block,
                literal_draft=literal_draft,
                refined_draft=refined_draft,
                glossary_subset=glossary_subset,
                provider_runner=ProviderRunner(provider_spec),
                model=model,
                style_profile_key=style_profile_key,
                retry_feedback=(
                    "Review only the previous judge's alleged issue(s), and decide whether each is supported by the supplied source and refined text. "
                    f"Previous judge feedback: {previous_judge_feedback}"
                    if previous_judge_feedback
                    else ""
                ),
                prompt_store=PromptStore(shared_prompts_dir()),
            )
            report.metadata["qa_route_index"] = index
            report.metadata["qa_fallback_used"] = index > 0
            if failures:
                report.metadata["qa_primary_failures"] = failures
            # A valid AI FAIL is evidence to adjudicate, not a provider crash.
            # Give the configured fallback an independent chance to verify it;
            # deterministic rule failures still return immediately above.
            if not report.passed and report.judge_provider != "rules" and index < len(routes) - 1:
                previous_judge_feedback = report.feedback
                failures.append(f"{provider_spec.name}: QA rejected draft: {report.feedback}")
                continue
            if previous_judge_feedback and report.passed and not _has_verbatim_adjudication_evidence(
                report.feedback,
                source_text=block.source_text,
                refined_text=refined_draft.refined_text,
            ):
                report.passed = False
                report.feedback = (
                    "QA disagreement unresolved: the fallback PASS did not quote a source passage "
                    "and its corresponding Thai passage verbatim."
                )
                report.metadata["qa_disagreement_unresolved"] = True
            if failures:
                report.metadata["qa_adjudication_failures"] = failures
            return report
        except ProviderOutputError as exc:
            failures.append(f"{provider_spec.name}: {exc}")
            if index == len(routes) - 1:
                raise
    raise RuntimeError("QA route list was empty.")


def _has_verbatim_adjudication_evidence(feedback: str, *, source_text: str, refined_text: str) -> bool:
    """Require a disagreeing PASS to cite both sides of the alleged issue."""
    fragments = re.findall(r"(?:`([^`]{2,120})`|[\"“']([^\"”']{2,120})[\"”'])", feedback)
    quoted = [next((part.strip() for part in pair if part.strip()), "") for pair in fragments]
    source_hits = [fragment for fragment in quoted if fragment in source_text]
    refined_hits = [fragment for fragment in quoted if fragment in refined_text]
    return bool(source_hits and refined_hits)
