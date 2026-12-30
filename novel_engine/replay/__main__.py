"""Command line of the replay tools: ``python3 -m novel_engine.replay``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from novel_engine.replay import compare, reference
from novel_engine.replay.output_path import would_be_tracked


CODE_ROOT = Path(__file__).resolve().parents[2]


def _refuse(message: str, code: int = 2) -> int:
    print(f"error: {message}", file=sys.stderr)
    return code


def _build_reference(args: argparse.Namespace, out_root: Path) -> int:
    try:
        summary = reference.build_reference(
            data_root=args.data_root, code_root=CODE_ROOT, out_root=out_root,
            tracked_at=args.tracked_at, novels=args.novel, replace=args.replace)
    except reference.UnknownNovelError as exc:
        return _refuse(str(exc))
    unmet = reference.gate(summary)
    for key in ("replayable_chapters", "replayable_novels", "replayable_quarantined"):
        print(f"{key}: {summary[key]}")
    print(f"unreplayable_by_reason: {json.dumps(summary['unreplayable_by_reason'])}")
    for key in (reference.KEPT_AFTER_FAILURE, reference.NOT_STORED):
        print(f"{key}: {summary[key]}")
    print(f"gate: not met ({'; '.join(unmet)})" if unmet else "gate: met")
    if args.replace and summary[reference.KEPT_AFTER_FAILURE]:
        return 5
    return 3 if unmet else 0


def _crosscheck(args: argparse.Namespace, out_root: Path) -> int:
    result = reference.crosscheck(data_root=args.data_root, out_root=out_root)
    print(f"matched: {result['matched']}")
    for key in ("differs", "no_recorded_file"):
        print(f"{key}: {len(result[key])}")
    return 0


def _compare(args: argparse.Namespace, out_root: Path) -> int:
    try:
        summary = compare.compare_candidate(
            data_root=args.data_root, code_root=CODE_ROOT, out_root=out_root, engine_name=args.engine,
            allow_same_engine=args.allow_same_engine)
    except compare.SameEngineError as exc:
        return _refuse(f"{exc}; use --allow-same-engine to do it anyway", code=4)
    mismatches = summary["mismatches"]
    print(f"engine: {summary['engine']}")
    print(f"reference engines: {', '.join(summary['reference_engines']) or 'none'}")
    print(f"compared: {summary['compared']}")
    print(f"matched: {summary['matched']}")
    print(f"mismatches: {len(mismatches)}")
    if "reference_summary" in summary:
        print(f"reference summary: {summary['reference_summary']}")
    for item in mismatches:
        error_type = f" ({item['error_type']})" if "error_type" in item else ""
        print(f"  {item['novel_id']} {item['run_id']} {item['chapter_id']}: {', '.join(item['keys'])}{error_type}")
    return 0 if summary["compared"] > 0 and not mismatches else 4


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m novel_engine.replay", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--data-root", type=Path, required=True, help="checkout that holds the recorded runs")
    shared.add_argument(
        "--out", type=Path,
        help="default: <data-root>/04_Work/replay; inside a Git checkout it must be ignored by Git")

    build = commands.add_parser(
        "build-reference", parents=[shared],
        help="replay the recorded runs; exit code 3 when the gate is not met, 5 when --replace kept an old entry")
    build.add_argument("--tracked-at", choices=reference.TRACKED_AT, default="auto")
    build.add_argument("--novel", action="append", metavar="ID", help="attempt only this novel; repeatable")
    build.add_argument(
        "--replace", action="store_true",
        help="also rebuild the good entries; each is replaced only by a new replayable result")
    build.set_defaults(handler=_build_reference)

    check = commands.add_parser(
        "crosscheck", parents=[shared], help="compare the reference set with what the runs recorded")
    check.set_defaults(handler=_crosscheck)

    candidate = commands.add_parser(
        "compare", parents=[shared],
        help="replay the reference set with another engine; exit code 4 unless every chapter matches")
    candidate.add_argument("--engine", choices=("novel_engine", "novel_pipeline"), default="novel_engine")
    candidate.add_argument(
        "--allow-same-engine", action="store_true",
        help="compare even when this engine built the whole reference set, which proves nothing about another")
    candidate.set_defaults(handler=_compare)

    args = parser.parse_args(argv)
    args.data_root = args.data_root.resolve()
    out_root = (args.out or args.data_root / "04_Work" / "replay").resolve()
    if would_be_tracked(out_root):
        return _refuse(f"--out is inside a Git checkout that does not ignore it: {out_root}")
    return args.handler(args, out_root)


if __name__ == "__main__":
    raise SystemExit(main())
