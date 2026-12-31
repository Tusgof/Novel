"""Check where the new engine's code lives and how it finds the shared folders."""

from __future__ import annotations

import ast
import inspect
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from novel_engine import paths
from novel_engine.paths import find_repo_root
from novel_engine.stages.qa import run_qa_stage
from novel_engine.stages.refine import run_refine_stage
from novel_engine.stages.translate import run_literal_translation_stage
from tests.support import ROOT


def span(path: Path, node: ast.stmt) -> set[tuple[Path, int]]:
    """Return the (path, line) places the statement covers."""
    return {(path, number) for number in range(node.lineno, node.end_lineno + 1)}


def assigned_names(node: ast.stmt) -> list[str]:
    targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
    return [target.id for target in targets if isinstance(target, ast.Name)]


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
            for token in ("novel_pipeline", "os.name", "RunLedger", "msvcrt", "taskkill", "powershell", "sys.platform"):
                self.assertNotIn(token, text, f"{path}: {token}")

    def test_no_tracked_python_file_imports_the_old_engine(self):
        listed = subprocess.run(
            ["git", "ls-files", "-z", "*.py"], cwd=ROOT, capture_output=True, check=True).stdout
        pattern = re.compile(r"^\s*(from|import)\s+novel_pipeline\b", re.MULTILINE)
        offenders = [
            name for name in listed.decode("utf-8").split("\0")
            if name and (ROOT / name).is_file() and pattern.search((ROOT / name).read_text(encoding="utf-8"))
        ]
        self.assertEqual(offenders, [])

    def test_the_old_package_is_gone(self):
        # Git leaves ignored __pycache__ folders behind, so look for source files, not for the folders.
        self.assertEqual(list((ROOT / "novel_pipeline").rglob("*.py")), [])
        self.assertEqual(list((ROOT / "Deep Sea Embers" / "novel_pipeline").rglob("*.py")), [])
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(project["tool"]["setuptools"]["packages"]["find"]["include"], ["novel_engine*"])

    def test_novel_folders_hold_no_code(self):
        registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
        folders = [novel["folder"] for novel in registry["novels"]]
        self.assertEqual(len(folders), 9)
        listed = subprocess.run(["git", "ls-files", "-z", "--", *folders], cwd=ROOT,
                                capture_output=True, check=True).stdout.decode("utf-8").split("\0")
        code = [name for name in listed if name.endswith((".py", ".sh", ".mjs", ".js", ".ts", "package.json"))]
        self.assertEqual(code, [])
        self.assertEqual([name for name in listed if "/reader-web/" in name or "/scripts/" in name], [])

    def test_novel_folders_keep_only_the_title_prompts(self):
        registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
        for novel in registry["novels"]:
            listed = subprocess.run(["git", "ls-files", "-z", "--", novel["folder"]], cwd=ROOT,
                                    capture_output=True, check=True).stdout.decode("utf-8").split("\0")
            prompts = sorted(Path(name).name for name in listed if "/prompts/" in name)
            with self.subTest(novel["folder"]):
                self.assertEqual(prompts, ["title_literal_translation.md", "title_refinement.md"])
                self.assertEqual([name for name in listed if "/00_Templates/" in name], [])

    def test_only_the_title_tool_reads_a_novels_own_prompts(self):
        engine = ROOT / "novel_engine"
        readers = sorted(path.relative_to(engine).as_posix() for path in engine.rglob("*.py")
                         if "workspace.prompts" in path.read_text(encoding="utf-8"))
        self.assertEqual(readers, ["title_tool.py"])

    def test_stages_require_a_prompt_store(self):
        for stage in (run_literal_translation_stage, run_refine_stage, run_qa_stage):
            parameter = inspect.signature(stage).parameters["prompt_store"]
            self.assertIs(parameter.default, inspect.Parameter.empty, stage.__name__)

    def test_methods_nothing_calls_are_gone(self):
        source = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "novel_engine").rglob("*.py"))
        for name in ("ensure_translation_ready", "pre_qa_blocks_runtime", "cache_skips_runtime"):
            self.assertNotIn(name, source)

    def test_the_repository_check_names_no_windows_command(self):
        source = (ROOT / "scripts/verify.py").read_text(encoding="utf-8")
        self.assertNotIn("npm.cmd", source)
        self.assertIn("['npm', 'run', task]", source)

    def test_guides_do_not_point_at_the_old_engine(self):
        guides = [ROOT / "ARCHITECTURE.md", ROOT / "NOVEL_OPERATOR_GUIDE.md", ROOT / "README.md",
                  *sorted((ROOT / ".agents" / "skills").rglob("*.md"))]
        gone = ("novel_pipeline", "inspect-block", "rerun-block", "scan-terms", "approve-terms",
                "test_translation.py", "novel_engine.cli")
        found = [(path.relative_to(ROOT).as_posix(), word) for path in guides
                 for word in gone if word in path.read_text(encoding="utf-8")]
        self.assertEqual(found, [])

    def test_only_novel_rules_names_a_novel(self):
        engine = ROOT / "novel_engine"
        registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
        novel_ids = [novel["slug"] for novel in registry["novels"]]
        checked = [path for path in engine.rglob("*.py")
                   if path != engine / "novel_rules.py"
                   and not any(path.is_relative_to(engine / skipped) for skipped in ("replay", "templates"))]
        self.assertTrue(novel_ids)
        self.assertIn(engine / "titles.py", checked)
        for path in checked:
            text = path.read_text(encoding="utf-8")
            for novel_id in novel_ids:
                self.assertNotIn(novel_id, text, f"{path}: {novel_id}")

    def test_no_unreferenced_top_level_names(self):
        # scripts/opencode_provider_shim.py calls the two provider helpers
        allowed = {"main", "_run_provider_process", "redact_secrets"}
        engine = ROOT / "novel_engine"
        mentions = defaultdict(set)  # word -> the (path, line) places that contain it
        definitions = defaultdict(set)  # top-level name -> the places its definitions cover
        listed = set()  # the places every __all__ and every import covers: naming is not using
        for path in [*engine.rglob("*.py"), *(ROOT / "tests").rglob("*.py")]:
            text = path.read_text(encoding="utf-8")
            for number, line in enumerate(text.splitlines(), start=1):
                for word in re.findall(r"\w+", line):
                    mentions[word].add((path, number))
            if not path.is_relative_to(engine):
                continue
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    listed |= span(path, node)
            for node in tree.body:
                names = assigned_names(node)
                if names == ["__all__"]:
                    listed |= span(path, node)
                    continue
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names = [node.name]
                if not path.is_relative_to(engine / "replay"):
                    for name in names:
                        definitions[name] |= span(path, node)
        self.assertLessEqual({"run_chapter", "TEMPLATES_DIR"}, definitions.keys())

        # A mention inside an unused definition is no use either, so repeat until nothing changes.
        unused: set[str] = set()
        ignored = set(listed)
        while found := {name for name in definitions.keys() - unused - allowed
                        if not mentions[name] - definitions[name] - ignored}:
            unused |= found
            for name in found:
                ignored |= definitions[name]
        self.assertEqual(unused, set())

    def test_no_unused_imports(self):
        for path in (ROOT / "novel_engine").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            for node in tree.body:
                if assigned_names(node) == ["__all__"]:
                    used |= set(ast.literal_eval(node.value))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import) or isinstance(node, ast.ImportFrom) and node.module != "__future__":
                    for alias in node.names:
                        name = (alias.asname or alias.name).partition(".")[0]
                        self.assertIn(name, used, f"{path}: {name} is imported and not used")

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
