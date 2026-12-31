"""Describe the engine a replay drives."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType

from novel_engine import paths
from novel_engine.providers import base, trace
from novel_engine.run import batch
from novel_engine.types import ProviderResponse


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
    if name == "novel_pipeline":
        raise ValueError("The old engine novel_pipeline was removed; "
                         "entries it built can still be compared, not rebuilt.")
    if name != "novel_engine":
        raise ValueError(f"Unknown engine: {name}")
    return EngineHandle(
        name=name,
        main=batch.main,
        runner_cls=base.ProviderRunner,
        response_cls=ProviderResponse,
        execution_error_cls=base.ProviderExecutionError,
        providers_module=base,
        shared_root_owner=paths,
        shared_root_attr="CODE_ROOT",
        redact=trace.redact_secrets,
    )
