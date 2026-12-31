"""Shared helpers for the novel_engine tests."""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping
import hashlib
import importlib.util
import inspect
import json
import os
from pathlib import Path
import sys
from types import ModuleType
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONFIGS = (
    "Deep Sea Embers/.system/config.yaml",
    "Horror Game Developers/.system/config.yaml",
    "Infinite Regressor Stories/.system/config.yaml",
    "One Hit Kill Swordmaster/.system/config.yaml",
    "Re Zero Watching Him Die Again and Again/.system/config.yaml",
    "Ten Day Ultimatum/.system/config.yaml",
)
PINNED_VALUES = ROOT / "tests/golden/old_engine_values.json"
LONGEST_STORED_TEXT = 2000


def snapshot(root: Path, *, skip: Path | None = None) -> dict[str, tuple[int, int]]:
    """Return the size and mtime of every file under root, leaving out the ``skip`` subtree.

    An empty directory is listed too, with a slash after its name and zeros.
    """
    files: dict[str, tuple[int, int]] = {}
    for directory, names, filenames in os.walk(root):
        if not names and not filenames:
            files[f"{Path(directory).relative_to(root).as_posix()}/"] = (0, 0)
        names[:] = [name for name in names if Path(directory, name) != skip]
        for filename in filenames:
            path = Path(directory, filename)
            if path == skip:
                continue
            stat = path.lstat()
            files[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return files


def load_script(relative: str) -> ModuleType:
    """Return a fresh copy of a script, so a test can replace its globals without touching another test."""
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(f"{path.stem}_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


def environment_without(*prefixes: str) -> dict[str, str]:
    """Return the environment without the variables that start with one of the prefixes."""
    return {name: value for name, value in os.environ.items() if not name.startswith(prefixes)}


def tree_digest(root: Path) -> dict[str, str]:
    """Return the SHA-256 of every file under root."""
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


def pinned(test_id: str) -> dict:
    """Return what the old engine gave for each case of one test, named ``<test file>::<test name>``.

    The values were captured from the old engine ``novel_pipeline`` by a script that lived in this repository
    from commit ``b30a48e`` (final form ``06f3950``) until it was deleted with the old engine, and could last run
    at ``48ec928``. Eight title-file error values were edited by hand in ``9852e6a`` to name the
    ``translate-titles`` command.
    """
    return json.loads(PINNED_VALUES.read_text(encoding="utf-8"))[test_id]


def storable(value, masks: Mapping[str, str]):
    """Return the value as the stored file holds it: plain JSON, texts masked, a long text as its digest."""
    if isinstance(value, dict):
        stored = {storable(str_key(key), masks): storable(item, masks) for key, item in value.items()}
        if len(stored) != len(value):
            raise ValueError(f"Two keys look the same once masked: {sorted(value)}")
        return stored
    if isinstance(value, (list, tuple)):
        return [storable(item, masks) for item in value]
    if isinstance(value, (str, Path)):
        text = str(value)
        for found in sorted(filter(None, masks), key=len, reverse=True):
            text = text.replace(found, masks[found])
        if len(text) > LONGEST_STORED_TEXT:
            return {"sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "length": len(text)}
        return text
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise TypeError(f"Cannot store a {type(value).__name__}: {value!r}")


def str_key(key) -> str:
    if not isinstance(key, str) or len(key) > LONGEST_STORED_TEXT:
        raise TypeError(f"Cannot store this key: {key!r}")
    return key


def storable_cases(cases: Iterable[tuple[str, object]], masks: Mapping[str, str]) -> dict:
    """Return the (case key, value) pairs as one test's entry of the stored file."""
    masks = {str(ROOT): "<REPO>", **masks}
    stored = {}
    for key, value in cases:
        key = storable(str_key(key), masks)
        if key in stored:
            raise ValueError(f"Two cases share the key {key!r}")
        stored[key] = storable(value, masks)
    return stored


class PinnedTestCase(unittest.TestCase):
    """Compare the engine's results with the ones captured from the old engine before it was removed."""

    maxDiff = None

    def pinned_test_id(self) -> str:
        return f"{Path(inspect.getfile(type(self))).stem}::{self._testMethodName}"

    def assert_pinned(self, cases: Iterable[tuple[str, object]], masks: Mapping[str, str] = {}) -> None:
        """Check every (case key, value) pair of this test; ``masks`` maps texts to their stand-ins."""
        actual, expected = storable_cases(cases, masks), pinned(self.pinned_test_id())
        self.assertEqual(sorted(actual), sorted(expected))
        for key, value in actual.items():
            with self.subTest(pinned=key):
                self.assertEqual(value, expected[key])


def setting_masks(config) -> dict[str, str]:
    """Return stand-ins for the texts that a novel's own settings put into prompts and results."""
    routes = [route for stage in config.stage_routing for route in routed_models(config, stage)]
    style = config.style_profile_for_name(config.default_style_profile)
    return {
        **dict.fromkeys(routes, "<MODEL>"),
        config.default_style_profile: "<STYLE>",
        style.instruction_text(): "<STYLE INSTRUCTIONS>",
        (config.workspace.system / "lean_voice.md").read_text(encoding="utf-8"): "<VOICE>",
    }


def routed_models(config, stage: str) -> list[str]:
    """Return the models configured for a stage, the first choice first."""
    return [config.stage_routing_for(stage).model, *(model for _, model in config.fallback_routes_for_stage(stage))]


def option_table(parser: argparse.ArgumentParser) -> dict:
    """Return what a parser accepts and says about it; its laid-out help differs between Python versions."""
    return {
        "description": parser.description,
        "options": [{
            "action": type(action).__name__, "names": action.option_strings, "dest": action.dest, "nargs": action.nargs,
            "const": action.const, "default": action.default, "type": getattr(action.type, "__name__", None),
            "choices": action.choices, "required": action.required, "metavar": action.metavar, "help": action.help,
        } for action in parser._actions],
    }
