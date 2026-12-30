"""Describe the engines a replay can drive."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType


@dataclass(frozen=True)
class EngineHandle:
    name: str
    main: Callable[[list[str]], int]
    runner_cls: type
    response_cls: type
    execution_error_cls: type
    providers_module: ModuleType  # the engine's providers.base
    shared_root_owner: ModuleType  # module holding the root of the shared prompts
    shared_root_attr: str
    redact: Callable[[str], str]  # what the trace writer applies to a prompt before hashing it


def load_engine(name: str) -> EngineHandle:
    # Import inside the branches so that loading one engine never needs the other.
    if name == "novel_pipeline":
        from novel_pipeline import lean
        from novel_pipeline.providers import base, trace
        from novel_pipeline.types import ProviderResponse

        main, shared_root_owner, shared_root_attr = lean.main, lean, "ROOT"
    elif name == "novel_engine":
        from novel_engine import paths
        from novel_engine.providers import base, trace
        from novel_engine.run import batch
        from novel_engine.types import ProviderResponse

        main, shared_root_owner, shared_root_attr = batch.main, paths, "CODE_ROOT"
    else:
        raise ValueError(f"Unknown engine: {name}")
    return EngineHandle(
        name=name,
        main=main,
        runner_cls=base.ProviderRunner,
        response_cls=ProviderResponse,
        execution_error_cls=base.ProviderExecutionError,
        providers_module=base,
        shared_root_owner=shared_root_owner,
        shared_root_attr=shared_root_attr,
        redact=trace.redact_secrets,
    )
