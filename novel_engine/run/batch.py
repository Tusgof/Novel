"""Run the chapter-aware Lean pipeline.

The production CLI delegates bounded runs here. It translates blocks
for transport safety, then refines, checks, and formats the assembled chapter
once. Every provider call is traced when ``--trace-dir`` is supplied.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from novel_engine.config import load_app_config
from novel_engine.files import atomic_write_json
from novel_engine.glossary import load_glossary_index
from novel_engine.run.chapter import ChapterQualityError, run_chapter
from novel_engine.run.checkpoints import utc_now
from novel_engine.run.gate import promote_staged_outputs, run_production_sentinel, trace_metrics
from novel_engine.run.glossary_terms import promote_reviewed_candidates
from novel_engine.source import load_chapter_source_and_blocks
from novel_engine.types import GlossaryEntry


def parse_chapters(value: str) -> list[str]:
    chapters: list[str] = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        range_match = re.fullmatch(r"(?:ch)?(\d+)\s*-\s*(?:ch)?(\d+)", item, re.IGNORECASE)
        if range_match:
            start = int(range_match.group(1))
            end = int(range_match.group(2))
            if start > end:
                raise ValueError(f"Invalid descending chapter range: {item}")
            chapters.extend(f"ch{number:03d}" for number in range(start, end + 1))
            continue
        if re.fullmatch(r"\d+", item):
            item = f"ch{int(item):03d}"
        if not re.fullmatch(r"ch\d+", item):
            raise ValueError(f"Invalid chapter id: {item}")
        chapters.append(item)
    if not chapters:
        raise ValueError("At least one chapter is required.")
    return list(dict.fromkeys(chapters))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--chapters", required=True, help="Comma-separated IDs, e.g. ch001,ch004")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--trace-dir", type=Path, default=None)
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument("--mode", choices=("production", "experiment"), default="production")
    parser.add_argument("--dry-run", action="store_true", help="Validate novel context and raw source without provider calls.")
    parser.add_argument("--resume", action="store_true", help="Reuse completed per-stage checkpoints in each chapter output directory.")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.run_id):
        parser.error("--run-id must be a single safe directory name")
    chapters = parse_chapters(args.chapters)
    config = load_app_config(args.config)
    if args.dry_run:
        for chapter_id in chapters:
            source, blocks = load_chapter_source_and_blocks(config, chapter_id)
            print(f"[DRY-RUN] {config.novel_id} {chapter_id}: {len(source.raw_text)} source chars, {len(blocks)} blocks")
        print(f"[DRY-RUN] workspace: {config.workspace.root}")
        print("[DRY-RUN] provider helpers resolved from the selected novel or shared workspace scripts")
        return 0
    if args.mode == "production":
        if args.output_dir is not None:
            parser.error("production output is selected by the novel config, not --output-dir")
        checkpoint_dir = (args.checkpoint_dir or config.workspace.work / "_lean_runs" / args.run_id).resolve()
        output_dir = checkpoint_dir / "_staged_output"
        trace_dir = (args.trace_dir or checkpoint_dir / "trace").resolve()
        run_root = (config.workspace.work / "_lean_runs").resolve()
        for path in (checkpoint_dir, trace_dir):
            if not path.is_relative_to(run_root) or path == run_root:
                parser.error("production checkpoint/trace paths must stay under the selected novel's 04_Work/_lean_runs")
    else:
        if args.output_dir is None or args.trace_dir is None:
            parser.error("experiment mode requires --output-dir and --trace-dir")
        output_dir = args.output_dir.resolve()
        checkpoint_dir = (args.checkpoint_dir or output_dir).resolve()
        trace_dir = args.trace_dir.resolve()
        work_root = config.workspace.work.resolve()
        for path in (output_dir, checkpoint_dir, trace_dir):
            if not path.is_relative_to(work_root) or path == work_root:
                parser.error("experiment paths must stay under the selected novel's 04_Work, outside product output")
    output_dir.mkdir(parents=True, exist_ok=True)
    trace_dir.mkdir(parents=True, exist_ok=True)
    os.environ["NOVEL_PIPELINE_TRACE_DIR"] = str(trace_dir)
    prior_report_path = checkpoint_dir / "lean_run_report.json"
    if args.mode == "experiment":
        prior_report_path = output_dir / "lean_experiment_report.json"
    prior_report: dict[str, Any] = {}
    if args.resume and prior_report_path.exists():
        try:
            prior_report = json.loads(prior_report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prior_report = {}
    if prior_report and (
        prior_report.get("novel_id") != config.novel_id
        or prior_report.get("run_id") != args.run_id
        or parse_chapters(str(prior_report.get("chapters_requested", ""))) != chapters
    ):
        parser.error("resume must keep the original novel, run ID and chapter scope")
    started_at = str(prior_report.get("started_at", "")) or utc_now()
    glossary = load_glossary_index(config.workspace.glossary_dir)
    results: list[dict[str, Any]] = []
    promoted_terms: list[GlossaryEntry] = []
    status = "complete"
    error = ""
    for chapter_id in chapters:
        print(f"[{args.run_id}] START {chapter_id}", flush=True)
        try:
            result = run_chapter(
                config,
                chapter_id,
                args.run_id,
                output_dir,
                trace_dir,
                resume=args.resume,
                glossary=glossary,
                checkpoint_root=checkpoint_dir,
            )
            if args.mode == "experiment":
                promoted, promotion_decisions = promote_reviewed_candidates(
                    review={"accepted": result.pop("glossary_candidates", [])},
                    glossary=glossary,
                )
                promoted_terms.extend(promoted)
                result["glossary_promoted_experiment_only"] = [entry.original_term for entry in promoted]
                result["glossary_promotion_decisions"] = promotion_decisions
            result["status"] = "staged"
            results.append(result)
            atomic_write_json(checkpoint_dir / chapter_id / "chapter_result.json", result)
            if args.mode == "experiment":
                atomic_write_json(
                    output_dir / "experiment_glossary_approved.json",
                    [entry.to_dict() for entry in glossary.values() if entry.metadata.get("experiment_only")],
                )
            print(f"[{args.run_id}] COMPLETE {chapter_id}", flush=True)
        except ChapterQualityError as exc:
            if args.mode != "production":
                status = "blocked"
                error = f"{type(exc).__name__}: {exc}"
                break
            # A chapter-local defect is quarantined so later chapters can keep
            # moving. The quarantined chapter remains unpublished and resumable.
            result = {
                "chapter_id": chapter_id,
                "status": "quarantined",
                "error": f"{type(exc).__name__}: {exc}",
                "staged_output": "",
            }
            results.append(result)
            atomic_write_json(checkpoint_dir / chapter_id / "chapter_result.json", result)
            print(f"[{args.run_id}] QUARANTINED {chapter_id}: {result['error']}", flush=True)
        except Exception as exc:
            status = "blocked"
            error = f"{type(exc).__name__}: {exc}"
            break
    sentinel = None
    sentinel_runs: list[dict[str, Any]] = []
    promoted_outputs: list[str] = []
    if args.mode == "production":
        for result in results:
            if result.get("status") != "staged":
                continue
            chapter_id = str(result["chapter_id"])
            try:
                chapter_sentinel = run_production_sentinel(
                    config,
                    run_id=args.run_id,
                    chapters=chapter_id,
                    staged_output_root=output_dir,
                )
                sentinel_runs.append({"chapter_id": chapter_id, **chapter_sentinel})
                result["sentinel"] = chapter_sentinel
                if chapter_sentinel["failed"]:
                    result["status"] = "quarantined"
                    result["error"] = "Production Sentinel reported blocker/major findings."
                    atomic_write_json(checkpoint_dir / chapter_id / "chapter_result.json", result)
                    continue
                promote_staged_outputs(config, [result], promoted=promoted_outputs)
                result["status"] = "promoted"
                atomic_write_json(checkpoint_dir / chapter_id / "chapter_result.json", result)
            except Exception as exc:
                status = "blocked"
                error = f"ProductionGateError: {exc}"
                break
        sentinel = {
            "failed": any(item.get("failed") for item in sentinel_runs),
            "runs": sentinel_runs,
        }
    quarantined = [result for result in results if result.get("status") == "quarantined"]
    if quarantined and status != "blocked":
        status = "partial"
        error = f"{len(quarantined)} chapter(s) quarantined for recovery."
    report = {
        "schema": "novel.lean-run.v1",
        "mode": args.mode,
        "run_id": args.run_id,
        "novel_id": config.novel_id,
        "chapters_requested": args.chapters,
        "started_at": started_at,
        "finished_at": utc_now(),
        "status": status,
        "chapters": results,
        "metrics": trace_metrics(trace_dir),
        "trace_dir": str(trace_dir),
        "output_dir": str(config.workspace.output if args.mode == "production" else output_dir),
        "staged_output_dir": str(output_dir) if args.mode == "production" else "",
        "promoted_outputs": promoted_outputs,
        "quarantined_chapters": [
            {"chapter_id": result["chapter_id"], "error": result.get("error", "")}
            for result in quarantined
        ],
        "checkpoint_dir": str(checkpoint_dir),
        "glossary_policy": "production-approved terms are projected into source copies; harvested terms remain proposed until separately reviewed",
        "experiment_glossary_promoted_count": len(promoted_terms),
        "experiment_glossary_promoted_terms": [entry.original_term for entry in promoted_terms],
        "checkpoint_policy": "reuse requires matching source, glossary, prompt, and upstream artifact hashes",
        "error": error,
        "sentinel": sentinel,
    }
    atomic_write_json(checkpoint_dir / "lean_run_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    # Workers inspect partial reports for recovery rather than treating a
    # nonzero quality result as an instruction to stop their entire work order.
    return 0 if status in {"complete", "partial"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
