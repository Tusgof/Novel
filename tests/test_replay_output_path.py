from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from novel_engine.replay.__main__ import main
from novel_engine.replay.engines import load_engine
from tests.replay_fixture import build_recorded_fixture
from tests.support import snapshot


class OutputPathTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()
        self.data_root = build_recorded_fixture(self.tmp / "data", load_engine("novel_engine")).data_root
        subprocess.run(["git", "init", "--quiet", str(self.data_root)], check=True)
        self._ignore("**/04_Work/")

    def _ignore(self, *rules):
        (self.data_root / ".gitignore").write_text("".join(f"{rule}\n" for rule in rules), encoding="utf-8")

    def _run(self, command, *arguments):
        """Return the exit code, what was printed, and what was printed as an error."""
        printed, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(printed), redirect_stderr(errors):
            code = main([command, "--data-root", str(self.data_root), *map(str, arguments)])
        return code, printed.getvalue(), errors.getvalue()

    def _assert_accepted(self, *arguments):
        # The fixture is too small for the gate, which is what exit code 3 says.
        # The comparison is of the engine with itself, which has to be allowed.
        self.assertEqual([self._run(command, *options, *arguments)[0] for command, *options in (
            ("build-reference",), ("crosscheck",), ("compare", "--allow-same-engine"))], [3, 0, 0])

    def _assert_refused(self, *arguments):
        before = snapshot(self.tmp)
        folders = {path for path in self.tmp.rglob("*") if path.is_dir()}
        for command in ("build-reference", "crosscheck", "compare"):
            with self.subTest(command):
                code, printed, errors = self._run(command, *arguments)
                self.assertEqual((code, printed), (2, ""))
                self.assertRegex(errors, r"\Aerror: [^\n]+\n\Z")
        self.assertEqual(snapshot(self.tmp), before)
        self.assertEqual({path for path in self.tmp.rglob("*") if path.is_dir()}, folders)

    def test_a_path_that_git_would_track_is_refused(self):
        for out in ("replay", "deep/er/replay", ".", "One Hit Kill Swordmaster/replay", ".git/replay"):
            with self.subTest(out):
                self._assert_refused("--out", self.data_root / out)

    def test_the_default_is_refused_when_git_would_track_it(self):
        self._ignore("**/_lean_runs/")
        self._assert_refused()

    def test_a_link_into_the_checkout_is_refused(self):
        (self.tmp / "link").symlink_to(self.data_root, target_is_directory=True)
        self._assert_refused("--out", self.tmp / "link/replay")

    def test_a_rule_for_some_files_only_is_not_enough(self):
        self._ignore("**/04_Work/", "*.json")
        self._assert_refused("--out", self.data_root / "replay")
        self._ignore("**/04_Work/", "replay/*", "!replay/candidate/")
        self._assert_refused("--out", self.data_root / "replay")

    def test_the_ignored_default_is_accepted(self):
        self._assert_accepted()

    def test_an_ignored_path_is_accepted_before_and_after_it_exists(self):
        self._ignore("**/04_Work/", "replay-out/")
        self._assert_accepted("--out", self.data_root / "replay-out")
        self._assert_accepted("--out", self.data_root / "replay-out")

    def test_a_path_outside_any_checkout_is_accepted(self):
        self._assert_accepted("--out", self.tmp / "elsewhere/replay")

    def test_git_variables_of_the_caller_do_not_decide(self):
        with patch.dict("os.environ", {"GIT_DIR": str(self.tmp / "none"), "GIT_WORK_TREE": str(self.tmp)}):
            self.assertEqual(self._run("compare", "--out", self.data_root / "replay")[0], 2)
            self.assertEqual(self._run("build-reference")[0], 3)


if __name__ == "__main__":
    unittest.main()
