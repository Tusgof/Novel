"""Command line of the engine: ``python3 -m novel_engine``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from novel_engine.adapters import get_adapter
from novel_engine.config import load_app_config
from novel_engine.fetch import load_or_build_manifest, resolve_chapter_meta, run_fetch_stage
from novel_engine.logging import configure_logging
from novel_engine.preflight import build_preflight_summary, print_preflight_summary
from novel_engine.project_setup import initialize_novel_project
from novel_engine.run import batch
from novel_engine.text_utils import parse_chapter_range
from novel_engine.title_tool import translate_chapter_titles


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="novel-pipeline",
        description="CLI for the novel translation pipeline.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to the selected novel's main config file. Required at the workspace root.",
    )
    parser.add_argument(
        "--novel",
        default=None,
        help="Novel ID override.",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Explicit run ID for resume or status.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-run of already-committed stages.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # run command
    run_parser = subparsers.add_parser("run", help="Run a full end-to-end pipeline for one chapter.")
    run_parser.add_argument("--input-file", type=Path, default=None, help="Path to source chapter file.")
    run_parser.add_argument("--text", default=None, help="Raw source text to translate (pasted).")
    run_parser.add_argument("--title", default="", help="Chapter title.")
    run_parser.add_argument("--chapter-id", default=None, help="Chapter ID. Defaults to novel ID if not set.")
    run_parser.add_argument("--run-id", default=argparse.SUPPRESS, help="Explicit run ID.")
    run_parser.add_argument("--force", action="store_true", default=argparse.SUPPRESS, help="Force re-run of already-committed stages.")
    run_parser.add_argument("--style-profile", default=None, help="Style profile key to use.")
    run_parser.add_argument("--range", dest="chapter_range", default="", help="Chapter range for batch mode (e.g. 'ch001-ch010' or 'ch001,ch003,ch007').")
    run_parser.add_argument("--stop-after", choices=["glossary-scan"], help="Stop after the specified stage (currently only 'glossary-scan' supported).")
    run_parser.add_argument("--adapter", default="", help="Fetch adapter name (e.g. 'piaotia'). Overrides config.")

    # resume command
    resume_p = subparsers.add_parser("resume", help="Resume a previously interrupted run.")
    resume_p.add_argument("--run-id", default=argparse.SUPPRESS, help="Run ID to resume.")
    resume_p.add_argument("--force", action="store_true", default=argparse.SUPPRESS, help="Force re-run of already-committed block stages.")
    resume_p.add_argument("--style-profile", default=None, help="Style profile key to use.")
    resume_p.add_argument("--until-chapter", default=None, help="Resume only until and including this chapter ID.")
    resume_p.add_argument("--until-block", default=None, help="Resume only until and including this block ID.")
    resume_p.add_argument(
        "--manual-action-mode",
        choices=["interactive", "stop"],
        default="interactive",
        help="How to handle manual prompts during resume.",
    )

    # status command
    status_p = subparsers.add_parser("status", help="Show status of runs.")
    status_p.add_argument("--run-id", default=argparse.SUPPRESS, help="Run ID to inspect.")

    preflight_p = subparsers.add_parser("preflight", help="Run environment, config, and git guardrail checks.")
    preflight_p.add_argument("--json", action="store_true", default=False, help="Print the preflight summary as JSON.")

    init_novel_p = subparsers.add_parser("init-novel", help="Scaffold a new novel project from the current workspace.")
    init_novel_p.add_argument("--project-root", type=Path, required=True, help="Target directory for the new novel project.")
    init_novel_p.add_argument("--title", required=True, help="Primary novel title.")
    init_novel_p.add_argument("--source-url", required=True, help="Primary source TOC/index URL used for fetch.")
    init_novel_p.add_argument("--novel-id", default="", help="Novel ID override. Defaults to a slug from title.")
    init_novel_p.add_argument("--alias", action="append", default=[], help="Alternate title. May be repeated.")
    init_novel_p.add_argument("--source-language", default="zh", help="Source language code.")
    init_novel_p.add_argument("--target-language", default="th", help="Target language code.")
    init_novel_p.add_argument("--genre", default="", help="Initial genre label.")
    init_novel_p.add_argument("--adapter", default="", help="Fetch adapter name. Leave empty for import-only (no inherited adapter).")
    init_novel_p.add_argument("--style-profile", default="", help="Default style profile key. Defaults to current config.")

    fetch_p = subparsers.add_parser("fetch", help="Fetch a chapter from a website adapter or local file.")
    fetch_p.add_argument("--adapter", default="", help="Fetch adapter name (e.g. 'piaotia').")
    fetch_p.add_argument("--toc-url", default="", help="TOC URL (overrides config).")
    fetch_p.add_argument("--input-file", type=Path, default=None, help="Path to source file.")
    fetch_p.add_argument("--chapter-id", default=None, help="Chapter ID.")

    lean_p = subparsers.add_parser("lean-run", help="Run the chapter-aware Lean production pipeline.")
    lean_p.add_argument("--chapters", required=True, help="Chapter range or comma-separated chapter IDs.")
    lean_p.add_argument("--run-id", required=True, help="Explicit bounded run ID.")
    lean_p.add_argument("--resume", action="store_true", help="Reuse valid Lean checkpoints.")
    lean_p.add_argument("--trace-dir", type=Path, default=None, help="Optional isolated provider trace directory.")
    lean_p.add_argument("--checkpoint-dir", type=Path, default=None, help="Optional checkpoint directory.")
    lean_p.add_argument("--dry-run", action="store_true", help="Validate paths and raw source without provider calls.")

    titles_p = subparsers.add_parser("translate-titles", help="Translate chapter titles through the configured title provider routes.")
    titles_p.add_argument("--range", dest="chapter_range", required=True, help="Chapter range (e.g. 'ch001-ch010' or 'ch001,ch003,ch007').")
    titles_p.add_argument("--run-id", default=argparse.SUPPRESS, help="Optional run ID recorded in the title files.")

    return parser


def cmd_run(args: argparse.Namespace, config) -> int:
    chapter_id = args.chapter_id or config.novel_id

    # Override adapter if provided
    if args.adapter:
        config.source.adapter = args.adapter

    unsupported = []
    if args.input_file or args.text or args.adapter:
        unsupported.append("input/adapter override")
    if args.force:
        unsupported.append("--force")
    if args.style_profile:
        unsupported.append("--style-profile")
    if args.stop_after:
        unsupported.append("--stop-after")
    if unsupported:
        print(
            "[ERROR] Lean runs accept only persisted raw source and the bounded chapter scope; "
            f"unsupported: {', '.join(unsupported)}.",
            file=sys.stderr,
        )
        return 1
    chapter_scope = args.chapter_range or chapter_id
    return cmd_lean_run(
        argparse.Namespace(
            chapters=chapter_scope,
            run_id=args.run_id or "",
            resume=False,
            trace_dir=None,
            checkpoint_dir=None,
        ),
        config,
    )


def cmd_resume(args: argparse.Namespace, config) -> int:
    run_id = args.run_id
    unsupported = []
    if args.force:
        unsupported.append("--force")
    if args.until_chapter or args.until_block:
        unsupported.append("--until-chapter/--until-block")
    if unsupported:
        print(f"[ERROR] Lean resume does not support legacy options: {', '.join(unsupported)}.", file=sys.stderr)
        return 1
    if not run_id:
        print("[ERROR] Lean resume requires --run-id.", file=sys.stderr)
        return 1
    report_path = config.workspace.work / "_lean_runs" / run_id / "lean_run_report.json"
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        chapters = report.get("chapters_requested", "")
    except (OSError, ValueError) as exc:
        print(f"[ERROR] Cannot load Lean checkpoint report: {exc}", file=sys.stderr)
        return 1
    if not chapters:
        print("[ERROR] Lean checkpoint report has no requested chapter scope.", file=sys.stderr)
        return 1
    return cmd_lean_run(
        argparse.Namespace(
            chapters=chapters,
            run_id=run_id,
            resume=True,
            trace_dir=None,
            checkpoint_dir=None,
        ),
        config,
    )


def cmd_status(args: argparse.Namespace, config) -> int:
    run_id = args.run_id
    run_root = config.workspace.work / "_lean_runs"
    if not run_id:
        candidates = sorted(
            (path for path in run_root.glob("*") if (path / "lean_run_report.json").exists()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            print("No Lean runs found.", file=sys.stderr)
            return 1
        run_id = candidates[0].name
    report_path = run_root / run_id / "lean_run_report.json"
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"[ERROR] Cannot load Lean run report: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_preflight(args: argparse.Namespace, config) -> int:
    summary = build_preflight_summary(config)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print_preflight_summary(summary)
    return 1 if summary.get("blocking_reasons") else 0


def cmd_init_novel(args: argparse.Namespace, config) -> int:
    try:
        result = initialize_novel_project(
            template_config=config,
            project_root=args.project_root,
            title=args.title,
            source_url=args.source_url,
            novel_id=args.novel_id or None,
            aliases=args.alias,
            source_language=args.source_language,
            target_language=args.target_language,
            genre=args.genre,
            adapter=args.adapter,
            style_profile=args.style_profile,
        )
    except Exception as exc:
        print(f"[ERROR] init-novel failed: {exc}", file=sys.stderr)
        return 1

    print(f"project_root: {result['project_root']}")
    print(f"config_path: {result['config_path']}")
    print(f"profile_path: {result['profile_path']}")
    if "research_profile_path" in result:
        print(f"research_profile_path: {result['research_profile_path']}")
    return 0


def cmd_fetch(args: argparse.Namespace, config) -> int:
    if args.adapter:
        config.source.adapter = args.adapter
    if args.toc_url:
        config.source.toc_url = args.toc_url

    if config.source.adapter:
        adapter = get_adapter(config.source)
        manifest = load_or_build_manifest(config=config, adapter=adapter, force=False)

        if not args.chapter_id:
            # Just print manifest
            print(f"Found {len(manifest)} chapters:")
            for m in manifest[:10]:
                print(f"  {m.chapter_id}: {m.title}")
            if len(manifest) > 10:
                print(f"  ... and {len(manifest) - 10} more")
            return 0

        chapter_meta = resolve_chapter_meta(manifest, args.chapter_id)
        print(f"Fetching: {chapter_meta.title} ({chapter_meta.url})")
        chapter = run_fetch_stage(
            config=config,
            chapter_id=chapter_meta.chapter_id,
            title=chapter_meta.title,
            adapter=adapter,
            chapter_meta=chapter_meta,
        )
        print(f"Fetched {len(chapter.raw_text)} chars -> {chapter.source_path or config.workspace.raw / chapter_meta.chapter_id / 'source.json'}")
        return 0

    if args.input_file:
        chapter_id = args.chapter_id or "local"
        cs = run_fetch_stage(
            config=config,
            chapter_id=chapter_id,
            title="",
            input_file=args.input_file,
        )
        print(f"[fetch] Loaded {len(cs.raw_text)} chars from {args.input_file}")
        return 0

    print("[fetch] Provide --adapter or --input-file.")
    return 1


def cmd_lean_run(args: argparse.Namespace, config) -> int:
    if not args.run_id:
        print("[ERROR] Lean production run requires --run-id.", file=sys.stderr)
        return 1
    try:
        argv = [
            "--config", str(config.config_path),
            "--chapters", str(args.chapters),
            "--run-id", str(args.run_id),
            "--mode", "production",
        ]
        if getattr(args, "resume", False):
            argv.append("--resume")
        if getattr(args, "trace_dir", None):
            argv.extend(["--trace-dir", str(args.trace_dir)])
        if getattr(args, "checkpoint_dir", None):
            argv.extend(["--checkpoint-dir", str(args.checkpoint_dir)])
        if getattr(args, "dry_run", False):
            argv.append("--dry-run")
        return batch.main(argv)
    except Exception as exc:
        print(f"[ERROR] Lean run failed: {exc}", file=sys.stderr)
        return 1


def cmd_translate_titles(args: argparse.Namespace, config) -> int:
    try:
        translate_chapter_titles(
            config=config,
            chapter_ids=parse_chapter_range(args.chapter_range),
            run_id=args.run_id or "",
        )
    except Exception as exc:
        print(f"[ERROR] Title translation failed: {exc}", file=sys.stderr)
        return 1
    return 0


COMMAND_HANDLERS = {
    "run": cmd_run,
    "lean-run": cmd_lean_run,
    "resume": cmd_resume,
    "status": cmd_status,
    "preflight": cmd_preflight,
    "init-novel": cmd_init_novel,
    "fetch": cmd_fetch,
    "translate-titles": cmd_translate_titles,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    configure_logging()

    if args.config is None:
        print("[ERROR] --config is required at the multi-novel workspace root. Select one novel explicitly.", file=sys.stderr)
        return 1

    try:
        config = load_app_config(args.config)
    except Exception as exc:
        print(f"[ERROR] Failed to load config: {exc}", file=sys.stderr)
        return 1

    if args.novel and args.novel != config.novel_id:
        print(
            f"[ERROR] --novel '{args.novel}' does not match the selected config novel '{config.novel_id}'. "
            "Select the correct .system/config.yaml instead.",
            file=sys.stderr,
        )
        return 1

    if config.raw_config.get("pipeline_engine") != "lean":
        print("[ERROR] The workspace CLI supports Lean configs only.", file=sys.stderr)
        return 1

    return COMMAND_HANDLERS[args.command](args, config)


if __name__ == "__main__":
    raise SystemExit(main())
