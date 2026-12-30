"""Translate one chapter: literal blocks, refinement, QA, formatting and term harvest."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from novel_engine.checks import apply_source_script_annotation_repairs, validate_formatted_text
from novel_engine.files import atomic_write_json
from novel_engine.glossary import load_glossary_index
from novel_engine.novel_rules import apply_tdu_repairs
from novel_engine.run.checkpoints import (
    checkpoint_input_hash,
    digest,
    glossary_digest,
    literal_from_dict,
    pipeline_prompt_digest,
    qa_from_dict,
    read_matching_checkpoint,
    refined_from_dict,
)
from novel_engine.run.glossary_terms import (
    chapter_glossary_subset,
    harvest_candidates,
    project_glossary_terms,
    review_proposed_candidates,
)
from novel_engine.run.routes import ChapterQualityError, run_literal, run_qa, run_refinement, set_trace_context
from novel_engine.source import load_chapter_source_and_blocks
from novel_engine.stages.format import split_long_paragraphs
from novel_engine.titles import resolve_chapter_output_title
from novel_engine.types import LiteralDraft, LiteralSentencePair, RefinedDraft, TextBlock


def _repair_refined_source_annotations(
    refined: RefinedDraft,
    *,
    novel_id: str = "",
    chapter_id: str = "",
) -> RefinedDraft:
    """Remove copied source-script annotations before Lean's deterministic QA."""
    repaired_text, source_script_repairs = apply_source_script_annotation_repairs(refined.refined_text)
    repaired_text, tdu_repairs = apply_tdu_repairs(
        repaired_text,
        novel_id=novel_id,
        chapter_id=chapter_id or refined.chapter_id,
    )
    if not source_script_repairs and not tdu_repairs:
        return refined
    return RefinedDraft(
        block_id=refined.block_id,
        chapter_id=refined.chapter_id,
        refined_text=repaired_text,
        provider=refined.provider,
        style_profile=refined.style_profile,
        source_text=refined.source_text,
        metadata={
            **refined.metadata,
            "source_script_annotation_repairs": source_script_repairs,
            "tdu_repairs": tdu_repairs,
        },
    )


def split_lean_long_paragraphs(text: str, max_len: int = 700) -> str:
    """Split over-dense Lean paragraphs at existing line boundaries.

    The refiner owns paragraph breaks, but a single-paragraph source can leave
    one block over the novel's density gate. A newline inside that block is a
    safe boundary: it changes spacing only, never words or their order.
    """
    output: list[str] = []
    for paragraph in text.split("\n\n"):
        if len(paragraph) <= max_len:
            output.append(paragraph)
            continue
        chunks: list[str] = []
        current: list[str] = []
        current_len = 0
        for line in paragraph.split("\n"):
            if len(line) > max_len:
                if current:
                    chunks.append("\n".join(current))
                    current = []
                    current_len = 0
                chunks.extend(
                    part
                    for part in split_long_paragraphs(line, max_len=max_len).split("\n\n")
                    if part
                )
                continue
            if current and current_len + 1 + len(line) > max_len:
                chunks.append("\n".join(current))
                current = [line]
                current_len = len(line)
            else:
                current_len += (1 if current else 0) + len(line)
                current.append(line)
        if current:
            chunks.append("\n".join(current))
        output.extend(chunks)
    return "\n\n".join(output)


def assemble_chapter_markdown(body: str, *, title: str, source_title: str = "") -> str:
    """Keep headings visible to QA, then remove only an exact leading title line.

    A paragraph may also contain section markers and the first story sentence.
    Never discard that paragraph or strip title-like lines elsewhere in the story.
    Unknown heading variants remain visible for the existing output gate to reject.
    """
    lines = body.strip().splitlines()
    if lines:
        candidate = re.sub(r"^#{1,6}\s+", "", lines[0].strip()).strip("*_` ")
        if candidate in {value.strip() for value in (title, source_title) if value.strip()}:
            lines = lines[1:]
    return f"# {title}\n\n" + "\n".join(lines).strip() + "\n"


def run_chapter(
    config: Any,
    chapter_id: str,
    run_id: str,
    output_dir: Path,
    trace_dir: Path,
    *,
    resume: bool = False,
    glossary: dict[str, Any] | None = None,
    checkpoint_root: Path | None = None,
) -> dict[str, Any]:
    source, blocks = load_chapter_source_and_blocks(config, chapter_id)
    output_title = resolve_chapter_output_title(config, chapter_id, source)
    glossary = glossary if glossary is not None else load_glossary_index(config.workspace.glossary_dir)
    source_hash = digest({"chapter_id": chapter_id, "title": source.title, "source": source.raw_text})
    glossary_hash = glossary_digest(glossary)
    prompt_hash = pipeline_prompt_digest(config)
    state_dir = (checkpoint_root or output_dir) / chapter_id
    state_dir.mkdir(parents=True, exist_ok=True)
    literal_checkpoint = state_dir / "literal_checkpoint.json"
    refined_checkpoint = state_dir / "refined_checkpoint.json"
    qa_checkpoint = state_dir / "qa_checkpoint.json"
    formatted_checkpoint = state_dir / "formatted_checkpoint.json"
    harvest_checkpoint = state_dir / "glossary_review.json"
    literal_pairs: list[LiteralSentencePair] = []
    block_records: list[dict[str, Any]] = []
    projection_records: list[dict[str, Any]] = []
    reused_stages: list[str] = []
    literal_input_hash = checkpoint_input_hash(
        stage="literal_translation",
        source_hash=source_hash,
        glossary_hash=glossary_hash,
        prompt_hash=prompt_hash,
    )
    literal_checkpoint_data = read_matching_checkpoint(literal_checkpoint, literal_input_hash) if resume else None
    if literal_checkpoint_data is not None:
        checkpoint = literal_checkpoint_data
        literal_draft = literal_from_dict(checkpoint["draft"])
        literal_pairs.extend(literal_draft.sentence_pairs)
        block_records = checkpoint.get("block_records", [])
        projection_records = checkpoint.get("projection_records", [])
        reused_stages.append("literal_translation")
    else:
        for block in blocks:
            glossary_subset = chapter_glossary_subset(block, glossary)
            projected_source, replacements = project_glossary_terms(block.source_text, glossary_subset)
            projected_block = TextBlock(
                block_id=block.block_id,
                chapter_id=block.chapter_id,
                block_index=block.block_index,
                source_text=projected_source,
                source_language=block.source_language,
                start_offset=block.start_offset,
                end_offset=block.end_offset,
                metadata=dict(block.metadata),
            )
            set_trace_context(run_id=run_id, chapter_id=chapter_id, stage="literal_translation", block_id=block.block_id)
            draft = run_literal(config, projected_block)
            literal_pairs.extend(draft.sentence_pairs)
            block_records.append(
                {
                    "block_id": block.block_id,
                    "source_chars": len(block.source_text),
                    "projected_source_chars": len(projected_source),
                    "literal_chars": sum(len(pair.literal_sentence) for pair in draft.sentence_pairs),
                }
            )
            projection_records.append(
                {
                    "block_id": block.block_id,
                    "replacement_count": len(replacements),
                    "replacements": replacements,
                }
            )
        literal_draft = LiteralDraft(
            block_id=f"{chapter_id}-assembled",
            chapter_id=chapter_id,
            sentence_pairs=tuple(literal_pairs),
            source_text=source.raw_text,
            provider="assembled_from_blocks",
        )
        atomic_write_json(
            literal_checkpoint,
            {
                "stage": "literal_translation",
                "input_hash": literal_input_hash,
                "draft": literal_draft.to_dict(),
                "block_records": block_records,
                "projection_records": projection_records,
            },
        )

    literal_text = "\n\n".join(pair.literal_sentence.strip() for pair in literal_pairs if pair.literal_sentence.strip()).strip()
    chapter_block = TextBlock(
        block_id=f"{chapter_id}-assembled",
        chapter_id=chapter_id,
        block_index=1,
        source_text=source.raw_text,
        source_language=source.source_language,
    )
    assembled_literal = literal_draft
    literal_hash = digest(literal_draft.to_dict())
    refinement_input_hash = checkpoint_input_hash(
        stage="refinement",
        source_hash=source_hash,
        glossary_hash=glossary_hash,
        prompt_hash=prompt_hash,
        dependencies={"literal_hash": literal_hash, "output_title": output_title},
    )
    refined_checkpoint_data = read_matching_checkpoint(refined_checkpoint, refinement_input_hash) if resume else None
    if refined_checkpoint_data is not None:
        refined = refined_from_dict(refined_checkpoint_data["draft"])
        reused_stages.append("refinement")
    else:
        set_trace_context(run_id=run_id, chapter_id=chapter_id, stage="refinement", block_id=chapter_block.block_id)
        refined = run_refinement(
            config=config,
            block=chapter_block,
            literal_draft=assembled_literal,
            glossary_subset=chapter_glossary_subset(chapter_block, glossary),
            style_profile_key=config.default_style_profile,
            output_title=output_title,
        )
        atomic_write_json(
            refined_checkpoint,
            {"stage": "refinement", "input_hash": refinement_input_hash, "draft": refined.to_dict()},
        )
    repaired_refined = _repair_refined_source_annotations(
        refined,
        novel_id=config.novel_id,
        chapter_id=chapter_id,
    )
    if repaired_refined is not refined:
        refined = repaired_refined
        atomic_write_json(
            refined_checkpoint,
            {"stage": "refinement", "input_hash": refinement_input_hash, "draft": refined.to_dict()},
        )
    qa = None
    refined_hash = digest(refined.to_dict())
    qa_input_hash = checkpoint_input_hash(
        stage="qa_judge",
        source_hash=source_hash,
        glossary_hash=glossary_hash,
        prompt_hash=prompt_hash,
        dependencies={"literal_hash": literal_hash, "refined_hash": refined_hash},
    )
    qa_checkpoint_data = read_matching_checkpoint(qa_checkpoint, qa_input_hash) if resume else None
    if qa_checkpoint_data is not None:
        cached_qa = qa_from_dict(qa_checkpoint_data["report"])
        # A failed QA checkpoint is evidence of where the run stopped, not a
        # successful stage. Reuse the refined artifact but adjudicate QA again.
        if cached_qa.passed:
            qa = cached_qa
            reused_stages.append("qa_judge")
    if qa is None:
        set_trace_context(run_id=run_id, chapter_id=chapter_id, stage="qa_judge", block_id=chapter_block.block_id)
        qa = run_qa(
            config=config,
            block=chapter_block,
            literal_draft=assembled_literal,
            refined_draft=refined,
            glossary_subset=chapter_glossary_subset(chapter_block, glossary),
            style_profile_key=config.default_style_profile,
        )
        atomic_write_json(qa_checkpoint, {"stage": "qa_judge", "input_hash": qa_input_hash, "report": qa.to_dict()})
    if not qa.passed:
        raise ChapterQualityError(f"Lean QA failed for {chapter_id}: {qa.feedback}")
    formatting_input_hash = checkpoint_input_hash(
        stage="formatting",
        source_hash=source_hash,
        glossary_hash=glossary_hash,
        prompt_hash=prompt_hash,
        dependencies={"refined_hash": refined_hash},
    )
    formatted_checkpoint_data = read_matching_checkpoint(formatted_checkpoint, formatting_input_hash) if resume else None
    if formatted_checkpoint_data is not None:
        formatted_data = formatted_checkpoint_data
        formatted = str(formatted_data["formatted"])
        formatter_provider = str(formatted_data["formatter_provider"])
        formatter_meta = dict(formatted_data.get("formatter_metadata", {}))
        reused_stages.append("formatting")
    else:
        set_trace_context(run_id=run_id, chapter_id=chapter_id, stage="formatting", block_id=chapter_block.block_id)
        # Formatting does not infer speakers or rewrite story content.
        formatted = re.sub(r"\n{3,}", "\n\n", refined.refined_text.replace("\r\n", "\n")).strip()
        formatted = split_lean_long_paragraphs(formatted, max_len=700)
        formatter_provider = "local"
        formatter_meta = {
            "policy": "preserve_content_and_markdown_normalize_spacing_split_dense_paragraphs",
            "max_paragraph_chars": 700,
        }
        atomic_write_json(
            formatted_checkpoint,
            {
                "stage": "formatting",
                "input_hash": formatting_input_hash,
                "formatted": formatted,
                "formatter_provider": formatter_provider,
                "formatter_metadata": formatter_meta,
            },
        )
    validation_issues = validate_formatted_text(formatted, source_text=refined.refined_text)
    if validation_issues:
        raise ChapterQualityError(
            f"Lean formatting validation failed for {chapter_id}: "
            + "; ".join(validation_issues)
        )
    chapter_output = assemble_chapter_markdown(formatted, title=output_title, source_title=source.title)
    output_chapter_dir = output_dir / chapter_id
    output_chapter_dir.mkdir(parents=True, exist_ok=True)
    (output_chapter_dir / f"{chapter_id}.md").write_text(chapter_output, encoding="utf-8")
    harvest_input_hash = checkpoint_input_hash(
        stage="term_harvest",
        source_hash=source_hash,
        glossary_hash=glossary_hash,
        prompt_hash=prompt_hash,
        dependencies={"formatted_hash": digest(formatted)},
    )
    harvest_checkpoint_data = read_matching_checkpoint(harvest_checkpoint, harvest_input_hash) if resume else None
    if harvest_checkpoint_data is not None:
        review = harvest_checkpoint_data
        reused_stages.append("term_harvest")
    else:
        proposed = harvest_candidates(
            config=config,
            chapter_id=chapter_id,
            source_text=source.raw_text,
            final_text=formatted,
            run_id=run_id,
            trace_dir=trace_dir,
        )
        review = review_proposed_candidates(candidates=proposed, source_text=source.raw_text, final_text=formatted)
        review["input_hash"] = harvest_input_hash
        atomic_write_json(harvest_checkpoint, review)
    proposed = review.get("accepted", [])
    atomic_write_json(state_dir / "glossary_proposed.json", proposed)
    return {
        "chapter_id": chapter_id,
        "source_chars": len(source.raw_text),
        "block_count": len(blocks),
        "block_records": block_records,
        "glossary_projection": projection_records,
        "literal_chars": len(literal_text),
        "refined_chars": len(refined.refined_text),
        "formatted_chars": len(formatted),
        "qa_passed": qa.passed,
        "qa_feedback": qa.feedback,
        "qa_metadata": qa.metadata,
        "refinement_metadata": refined.metadata,
        "formatter_provider": formatter_provider,
        "formatter_metadata": formatter_meta,
        "glossary_proposed_count": len(proposed),
        "glossary_review_rejected_count": len(review.get("rejected", [])),
        "glossary_candidates": review.get("accepted", []),
        "reused_stages": reused_stages,
        "resumed_from_checkpoints": bool(reused_stages),
        "staged_output": str(output_chapter_dir / f"{chapter_id}.md"),
    }
