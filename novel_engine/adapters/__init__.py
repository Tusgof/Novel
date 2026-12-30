"""Fetch adapter registry."""
from __future__ import annotations

from novel_engine.adapters.base import FetchAdapter
from novel_engine.types import SourceConfig


_ADAPTER_REGISTRY: dict[str, type[FetchAdapter]] = {}


def register_adapter(name: str, cls: type[FetchAdapter]) -> None:
    _ADAPTER_REGISTRY[name] = cls


def get_adapter(source_config: SourceConfig) -> FetchAdapter:
    """Look up and instantiate the adapter for the given source config."""
    name = source_config.adapter
    if name not in _ADAPTER_REGISTRY:
        available = ", ".join(sorted(_ADAPTER_REGISTRY)) or "(none)"
        raise ValueError(
            f"Unknown fetch adapter '{name}'. Available: {available}"
        )
    cls = _ADAPTER_REGISTRY[name]
    return cls(source_config)


# -- register built-in adapters on import --
from novel_engine.adapters.piaotia import PiaotiaAdapter  # noqa: E402
from novel_engine.adapters.local_raw import LocalRawAdapter  # noqa: E402
from novel_engine.adapters.roliascan import RoliascanAdapter  # noqa: E402
from novel_engine.adapters.novel543 import Novel543Adapter  # noqa: E402
from novel_engine.adapters.wetriedtls import WetriedtlsAdapter  # noqa: E402
from novel_engine.adapters.fanfiction_jina import FanfictionJinaAdapter  # noqa: E402
from novel_engine.adapters.wntl_markdown import WntlMarkdownAdapter  # noqa: E402
from novel_engine.adapters.xszj import XszjAdapter  # noqa: E402
from novel_engine.adapters.toonnovel import ToonnovelAdapter  # noqa: E402

register_adapter("local_raw", LocalRawAdapter)
register_adapter("piaotia", PiaotiaAdapter)
register_adapter("roliascan", RoliascanAdapter)
register_adapter("novel543", Novel543Adapter)
register_adapter("wetriedtls", WetriedtlsAdapter)
register_adapter("fanfiction_jina", FanfictionJinaAdapter)
register_adapter("wntl_markdown", WntlMarkdownAdapter)
register_adapter("xszj", XszjAdapter)
register_adapter("toonnovel", ToonnovelAdapter)

__all__ = ["FetchAdapter", "get_adapter", "register_adapter"]
