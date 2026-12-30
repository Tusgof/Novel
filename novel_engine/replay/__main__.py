"""Command line of the replay tools: ``python3 -m novel_engine.replay``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from novel_engine.replay import compare, reference


CODE_ROOT = Path(__file__).resolve().parents[2]


def _build_reference(args: argparse.Namespace, out_root: Path) -> int:
    summary = reference.build_reference(
        data_root=args.data_root, code_root=CODE_ROOT, out_root=out_root,
        tracked_at=args.tracked_at, novels=args.novel)
    unmet = reference.gate(summary)
    for key in ("replayable_chapters", "replayable_novels", "replayable_quarantined"):
        print(f"{key}: {summary[key]}")
    print(f"unreplayable_by_reason: {json.dumps(summary['unreplayable_by_reason'])}")
    print(f"gate: not met ({'; '.join(unmet)})" if unmet else "gate: met")
    return 3 if unmet else 0


def _crosscheck(args: argparse.Namespace, out_root: Path) -> int:
    result = reference.crosscheck(data_root=args.data_root, out_root=out_root)
    print(f"matched: {result['matched']}")
    for key in ("differs", "no_recorded_file"):
        print(f"{key}: {len(result[key])}")
    return 0


def _compare(args: argparse.Namespace, out_root: Path) -> int:
    summary = compare.compare_candidate(
        data_root=args.data_root, code_root=CODE_ROOT, out_root=out_root, engine_name=args.engine)
    mismatches = summary["mismatches"]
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
    shared.add_argument("--out", type=Path, help="default: <data-root>/04_Work/replay")

    build = commands.add_parser(
        "build-reference", parents=[shared], help="replay the recorded runs; exit code 3 when the gate is not met")
    build.add_argument("--tracked-at", choices=reference.TRACKED_AT, default="auto")
    build.add_argument("--novel", action="append", metavar="ID", help="limit the build to this novel; repeatable")
    build.set_defaults(handler=_build_reference)

    check = commands.add_parser(
        "crosscheck", parents=[shared], help="compare the reference set with what the runs recorded")
    check.set_defaults(handler=_crosscheck)

    candidate = commands.add_parser(
        "compare", parents=[shared],
        help="replay the reference set with another engine; exit code 4 unless every chapter matches")
    candidate.add_argument("--engine", choices=("novel_engine", "novel_pipeline"), default="novel_engine")
    candidate.set_defaults(handler=_compare)

    args = parser.parse_args(argv)
    args.data_root = args.data_root.resolve()
    return args.handler(args, args.out or args.data_root / "04_Work" / "replay")


if __name__ == "__main__":
    raise SystemExit(main())
