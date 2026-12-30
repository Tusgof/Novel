"""Write old_engine_values.json: run the pinned tests on the old engine and store what they would compare.

Run ``python3 tests/golden/capture_from_old_engine.py`` from the repository root while novel_pipeline/ still exists.

The tests hold the cases, so the cases captured are the cases tested. Each test module below has its names for the
new engine replaced by the old engine's equivalents, and assert_pinned stores its values instead of comparing them.
The tests' literal expectations are checked on the old engine along the way. Any call that still reaches the new
engine's own code stops the capture.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from novel_engine.replay.engines import load_engine
from novel_pipeline import adapters, cli, config, lean, pipeline, preflight, prompts, types
from novel_pipeline.providers import base
from novel_pipeline.stages import fetch, format, helpers, qa, refine, translate
from tests import support


def load_old_title_script():
    path = ROOT / "Deep Sea Embers/scripts/translate_chapter_titles.py"
    spec = importlib.util.spec_from_file_location("old_translate_chapter_titles", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_old_engine(name: str):
    return load_engine("novel_pipeline")


def main_reading_argv(argv, main=cli.main):
    """Give the old main the argument list it takes from sys.argv."""
    with patch.object(sys, "argv", ["novel-pipeline", *argv]):
        return main()


cli.main = main_reading_argv

# Test module -> (its name for a part of the new engine -> the old engine's part, the tests to capture).
CAPTURES = {
    "test_engine_adapters": ({
        "new_adapters": adapters, "new_fetch": fetch, "ChapterMeta": types.ChapterMeta,
    }, {"OldEngineValueTests": (
        "test_every_old_adapter_name_is_registered",
        "test_fetch_builds_the_same_manifest_and_source_as_the_old_engine",
    )}),
    "test_engine_cli": ({
        "cli": cli, "LEAN_MAIN": "novel_pipeline.lean.main", "GET_ADAPTER": "novel_pipeline.adapters.get_adapter",
    }, {"CliTests": (
        "test_kept_commands_have_the_same_options_as_the_old_cli",
        "test_run_commands_forward_the_same_arguments_as_the_old_cli",
        "test_a_failing_run_is_reported_like_the_old_cli",
        "test_status_and_resume_match_the_old_cli",
        "test_preflight_prints_and_exits_like_the_old_cli",
        "test_init_novel_passes_and_prints_the_same_as_the_old_cli",
        "test_fetch_from_a_file_matches_the_old_cli",
        "test_fetch_from_an_adapter_matches_the_old_cli",
    )}),
    "test_engine_pinned_values": ({
        "new_checks": SimpleNamespace(
            _FORMATTING_PROVIDER_META_MARKERS=pipeline._FORMATTING_PROVIDER_META_MARKERS,
            validate_formatted_text=pipeline.validate_formatted_text,
            apply_source_script_annotation_repairs=pipeline._apply_source_script_annotation_repairs),
        "new_config": config,
        "new_rules": SimpleNamespace(
            HGD_TITLE_MAP=pipeline.HGD_TITLE_MAP, HGD_TITLE_RE=pipeline.HGD_TITLE_RE,
            normalize_hgd_chapter_title=pipeline._normalize_hgd_chapter_title,
            looks_like_hgd_english_title=pipeline._looks_like_hgd_english_title,
            looks_like_irs_english_title=pipeline._looks_like_irs_english_title,
            _TDU_REPAIR_RULES=lean._TDU_REPAIR_RULES, _TDU_CHAPTER_REPAIR_RULES=lean._TDU_CHAPTER_REPAIR_RULES,
            apply_tdu_repairs=lean._apply_tdu_repairs),
        "new_prompts": prompts,
        "new_source": SimpleNamespace(load_chapter_source_and_blocks=pipeline._load_chapter_source_and_blocks),
        "new_titles": SimpleNamespace(resolve_chapter_output_title=pipeline._resolve_chapter_output_title),
        "new_types": types,
        "new_base": base,
        "new_batch": SimpleNamespace(main=lean.main, parse_chapters=lean._parse_chapters),
        "new_chapter": SimpleNamespace(split_lean_long_paragraphs=lean._split_lean_long_paragraphs),
        "new_cp": SimpleNamespace(
            checkpoint_input_hash=lean._checkpoint_input_hash, pipeline_prompt_digest=lean._pipeline_prompt_digest,
            glossary_digest=lean._glossary_digest),
        "new_gate": SimpleNamespace(trace_metrics=lean._trace_metrics),
        "new_terms": SimpleNamespace(
            chapter_glossary_subset=lean._chapter_glossary_subset, project_glossary_terms=lean.project_glossary_terms,
            review_proposed_candidates=lean._review_proposed_candidates,
            promote_reviewed_candidates=lean._promote_reviewed_candidates),
        "new_routes": SimpleNamespace(
            run_literal=lean._run_literal_with_configured_fallbacks,
            run_refinement=lean._run_refinement_with_configured_fallbacks,
            run_qa=lean._run_qa_with_configured_fallbacks),
        "new_format": SimpleNamespace(
            split_long_paragraphs=format._split_long_paragraphs, format_block_text=format.format_block_text,
            cleanup_provider_formatted_text=format.cleanup_provider_formatted_text),
        "new_helpers": helpers, "new_qa": qa, "new_refine": refine, "new_translate": translate,
    }, {"PortedFunctionTests": (
        "test_titles_match_the_old_engine",
        "test_hgd_title_rules_match_the_old_engine",
        "test_format_checks_match_the_old_engine",
        "test_annotation_repairs_match_the_old_engine",
        "test_blocks_match_the_old_engine",
        "test_tdu_repairs_match_the_old_engine",
        "test_formatting_matches_the_old_engine",
        "test_stages_match_the_old_engine",
        "test_stage_helpers_match_the_old_engine",
        "test_glossary_projection_matches_the_old_engine",
        "test_candidate_review_and_promotion_match_the_old_engine",
        "test_checkpoint_hashes_match_the_old_engine",
        "test_long_paragraph_split_matches_the_old_engine",
        "test_routes_match_the_old_engine",
        "test_command_line_matches_the_old_engine",
        "test_dry_run_and_resume_guard_match_the_old_engine",
        "test_trace_metrics_match_the_old_engine",
    )}),
    "test_engine_providers": ({
        "new_base": base, "ProviderSpec": types.ProviderSpec, "ProviderRequest": types.ProviderRequest,
        "ProviderResponse": types.ProviderResponse,
    }, {"ProviderTests": (
        "test_new_and_old_build_the_same_command",
        "test_new_and_old_classify_responses_the_same",
    )}),
    "test_engine_run": ({
        "load_engine": load_old_engine, "load_app_config": config.load_app_config,
        "load_glossary_index": lean.load_glossary_index, "CHECKPOINT_HASH": "novel_pipeline.lean._checkpoint_input_hash",
        "checkpoints": SimpleNamespace(digest=lean._digest, pipeline_prompt_digest=lean._pipeline_prompt_digest),
    }, {
        "ErrorPathTests": (
            "test_a_missing_sentinel_blocks_the_run_and_promotes_nothing",
            "test_text_that_fails_the_formatting_check_is_quarantined",
            "test_a_malformed_term_harvest_answer_blocks_the_run",
            "test_an_unreadable_checkpoint_is_made_again",
        ),
        "ExperimentModeTests": ("test_experiment_mode_writes_the_same_report_as_the_old_engine",),
    }),
    "test_engine_setup": ({
        "new_preflight": preflight, "load_app_config": config.load_app_config,
        **{name: getattr(types, name) for name in (
            "AppConfig", "BatchDefaults", "ChunkingPolicy", "ProviderSpec", "ResearchProfile", "SourceConfig",
            "StageRouting", "StyleProfile", "WorkspacePaths")},
    }, {"PreflightTests": ("test_preflight_summary_matches_the_old_engine",)}),
    "test_engine_title_tool": ({
        "title_tool": load_old_title_script(), "load_app_config": config.load_app_config,
        "ProviderRunner": base.ProviderRunner, "ProviderResponse": types.ProviderResponse,
    }, {"TitleToolTests": (
        "test_new_tool_matches_the_old_script",
        "test_answer_that_drops_an_approved_term_fails_the_same_way",
    )}),
    "test_replay_chapter": ({
        "load_engine": load_old_engine, "engine_config": config,
    }, {"NewEngineReplayTests": ("test_new_engine_matches_the_old_engine_on_the_synthetic_run",)}),
}


@contextlib.contextmanager
def new_engine_forbidden():
    """Fail when code of novel_engine runs, apart from the replay harness, which drives either engine.

    This sees calls in this thread only: a constant read from the new engine would go unnoticed.
    """
    reached = set()

    def watch(frame, event, _argument):
        module = frame.f_globals.get("__name__", "")
        if event == "call" and module.startswith("novel_engine.") and not module.startswith("novel_engine.replay."):
            reached.add(f"{module}.{frame.f_code.co_name}")

    sys.setprofile(watch)
    try:
        yield
    finally:
        sys.setprofile(None)
    if reached:
        raise SystemExit(f"The new engine ran during the capture: {sorted(reached)}")


def capture() -> dict:
    values = {}

    def store(test, cases, masks={}):
        values[test.pinned_test_id()] = support.storable_cases(cases, masks)

    for module_name, (replacements, tests) in CAPTURES.items():
        module = importlib.import_module(f"tests.{module_name}")
        suite = unittest.TestSuite(getattr(module, class_name)(test_name)
                                   for class_name, names in tests.items() for test_name in names)
        wanted = {f"{module_name}::{test_name}" for names in tests.values() for test_name in names}
        with contextlib.ExitStack() as stack:
            for name, part in replacements.items():
                stack.enter_context(patch.object(module, name, part))
            stack.enter_context(patch.object(support.PinnedTestCase, "assert_pinned", store))
            stack.enter_context(new_engine_forbidden())
            result = unittest.TextTestRunner(verbosity=0, buffer=True).run(suite)
        if not result.wasSuccessful() or not wanted <= values.keys():
            raise SystemExit(f"{module_name}: the old engine does not meet the tests' own expectations")
    return values


if __name__ == "__main__":
    captured = capture()
    support.PINNED_VALUES.write_text(
        json.dumps(captured, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(captured)} tests, {sum(map(len, captured.values()))} cases -> {support.PINNED_VALUES.relative_to(ROOT)}")
