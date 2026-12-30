from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from novel_engine.types import json_safe


def ensure_parent_dir(path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def atomic_write_text(path: Path | str, text: str, *, encoding: str = "utf-8") -> Path:
    target = ensure_parent_dir(path)
    with NamedTemporaryFile(
        mode="w",
        encoding=encoding,
        newline="\n",
        delete=False,
        dir=str(target.parent),
    ) as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
        temp_path = Path(handle.name)
    os.replace(temp_path, target)
    return target


def atomic_write_json(
    path: Path | str,
    data: Any,
    *,
    indent: int = 2,
    sort_keys: bool = True,
) -> Path:
    payload = json.dumps(json_safe(data), ensure_ascii=False, indent=indent, sort_keys=sort_keys)
    return atomic_write_text(path, payload + "\n")


def read_text_if_exists(path: Path | str, *, encoding: str = "utf-8") -> str | None:
    target = Path(path)
    if not target.exists():
        return None
    return target.read_text(encoding=encoding)


__all__ = [
    "atomic_write_json",
    "atomic_write_text",
    "ensure_parent_dir",
    "read_text_if_exists",
]
