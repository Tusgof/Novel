"""Check where the new engine's code lives and how it finds the shared folders."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_engine import paths
from novel_engine.paths import find_repo_root
from tests.support import ROOT


class LayoutTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def test_engine_has_no_legacy_or_windows_code(self):
        engine = ROOT / "novel_engine"
        checked = [path for path in engine.rglob("*.py")
                   if not path.is_relative_to(engine / "replay")]  # the harness names the old engine on purpose
        self.assertIn(engine / "providers/base.py", checked)
        for path in checked:
            text = path.read_text(encoding="utf-8")
            for token in ("novel_pipeline", "os.name", "RunLedger"):
                self.assertNotIn(token, text, f"{path}: {token}")

    def test_find_repo_root_supports_both_layouts(self):
        (self.root / "scripts").mkdir()
        (self.root / "Demo Novel").mkdir()
        (self.root / "novels/demo").mkdir(parents=True)
        self.assertEqual(find_repo_root(self.root / "Demo Novel"), self.root)
        self.assertEqual(find_repo_root(self.root / "novels/demo"), self.root)

    def test_find_repo_root_falls_back_to_the_parent(self):
        self.assertEqual(find_repo_root(self.root / "lonely"), self.root)

    def test_shared_prompts_follow_the_code_root_at_call_time(self):
        self.assertEqual(paths.shared_prompts_dir(), ROOT / "prompts/lean")
        with patch.object(paths, "CODE_ROOT", self.root):
            self.assertEqual(paths.shared_prompts_dir(), self.root / "prompts/lean")


if __name__ == "__main__":
    unittest.main()
