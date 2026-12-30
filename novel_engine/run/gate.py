"""Measure a run, gate its staged chapters with the Sentinel and promote the ones that pass."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from novel_engine.paths import find_repo_root


def trace_metrics(trace_dir: Path) -> dict[str, Any]:
    calls = 0
    failures = 0
    stage_counts: dict[str, int] = {}
    usage_totals: dict[str, float] = {}
    cost = 0.0
    cost_seen = False
    provider_seconds = 0.0
    for path in sorted(trace_dir.glob("*.json")):
        try:
            event = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if event.get("schema") != "novel.provider-trace.v1":
            continue
        calls += 1
        stage = str(event.get("stage", "unknown"))
        stage_counts[stage] = stage_counts.get(stage, 0) + 1
        response = event.get("response", {})
        provider_seconds += float(response.get("duration_seconds") or 0)
        if response.get("failure_kind"):
            failures += 1
        usage = response.get("usage", {})
        if isinstance(usage, dict) and isinstance(usage.get("usage"), dict):
            usage = usage["usage"]
        if isinstance(usage, dict):
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                value = usage.get(key)
                if isinstance(value, (int, float)):
                    usage_totals[key] = usage_totals.get(key, 0.0) + float(value)
            value = usage.get("cost")
            if isinstance(value, (int, float)):
                cost += float(value)
                cost_seen = True
    return {
        "provider_calls": calls,
        "provider_failures": failures,
        "provider_seconds": round(provider_seconds, 3),
        "calls_by_stage": stage_counts,
        "usage_totals": usage_totals,
        "cost": cost if cost_seen else None,
        "cost_status": "measured" if cost_seen else "provider_did_not_report_cost",
    }


def run_production_sentinel(config: Any, *, run_id: str, chapters: str, staged_output_root: Path) -> dict[str, Any]:
    """Run the shared Sentinel against only this novel and chapter range."""
    workspace_root = find_repo_root(config.workspace.root).resolve()
    sentinel_path = workspace_root / "scripts" / "sentinel_quality_report.py"
    if not sentinel_path.exists():
        raise RuntimeError(f"Shared Sentinel is missing: {sentinel_path}")
    env_keys = (
        "NOVEL_SENTINEL_WORKSPACE_ROOT",
        "NOVEL_SENTINEL_REGISTRY_PATH",
        "NOVEL_SENTINEL_REPORT_ROOT",
        "NOVEL_SENTINEL_NOVEL",
        "NOVEL_SENTINEL_OUTPUT_ROOT",
        "NOVEL_SENTINEL_STAGE_ONLY",
        "NOVEL_SENTINEL_SKIP_EXISTING_GUARDRAILS",
    )
    previous_env = {key: os.environ.get(key) for key in env_keys}
    os.environ["NOVEL_SENTINEL_WORKSPACE_ROOT"] = str(workspace_root)
    os.environ["NOVEL_SENTINEL_REGISTRY_PATH"] = str(workspace_root / "00_Config" / "novel_registry.json")
    os.environ["NOVEL_SENTINEL_REPORT_ROOT"] = str(workspace_root / "07_Reports/generated")
    os.environ["NOVEL_SENTINEL_NOVEL"] = config.novel_id
    os.environ["NOVEL_SENTINEL_OUTPUT_ROOT"] = str(staged_output_root)
    os.environ["NOVEL_SENTINEL_STAGE_ONLY"] = "1"
    os.environ.pop("NOVEL_SENTINEL_SKIP_EXISTING_GUARDRAILS", None)
    spec = importlib.util.spec_from_file_location("novel_shared_sentinel", sentinel_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load shared Sentinel: {sentinel_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        result = module.generate_sentinel_report(
            scope=f"lean-{run_id}-{chapters}",
            novel=config.novel_id,
            chapters=chapters,
            fail_on="major",
            skip_advisory_english=True,
        )
    finally:
        for key, value in previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        sys.modules.pop(spec.name, None)
    return {
        "counts": result["counts"],
        "failed": bool(result["failed"]),
        "json_path": str(result["json_path"]),
        "md_path": str(result["md_path"]),
    }


def promote_staged_outputs(config: Any, results: list[dict[str, Any]], *, promoted: list[str] | None = None) -> list[str]:
    """Copy only Sentinel-approved staged Markdown into the selected novel."""
    promoted = promoted if promoted is not None else []
    for result in results:
        if not Path(str(result["staged_output"])).is_file():
            raise RuntimeError(f"Missing staged output for {result['chapter_id']}")
    for result in results:
        staged = Path(str(result["staged_output"])).resolve()
        if not staged.is_file():
            raise RuntimeError(f"Missing staged output for {result['chapter_id']}: {staged}")
        chapter_id = str(result["chapter_id"])
        destination = (config.workspace.output / chapter_id / f"{chapter_id}.md").resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f".{destination.name}.lean-promotion.tmp")
        try:
            shutil.copyfile(staged, temporary)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        promoted.append(str(destination))
    return promoted
