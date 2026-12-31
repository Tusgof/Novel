"""Check that the guides name only files and commands that exist."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

from tests.support import ROOT


GUIDES = [ROOT / "README.md", ROOT / "AGENTS.md", ROOT / "docs/operator-guide.md", ROOT / "docs/architecture.md",
          ROOT / "HERDR_WORKER_PROTOCOL.md", ROOT / "MoonRead/README.md",
          ROOT / "00_Config/language_playbooks/chinese_to_thai.md",
          *sorted((ROOT / ".agents" / "skills").rglob("*.md"))]
SKILLS = sorted((ROOT / ".agents" / "skills").rglob("*.md"))
WINDOWS = ("powershell", "npm.cmd", "npx.cmd", "$env:")
# What the old engine did and this one does not: stage-level reruns, a run ledger, report commands.
OLD_ENGINE = ("report recovery-drill", "report provider-usage", "report glossary", "ledger",
              "failed block", "--manual-action-mode", "All six configs", "earliest stage")
# Commands, files and Windows forms that no longer exist in this repository.
GONE = ("novel_pipeline", "inspect-block", "rerun-block", "scan-terms", "approve-terms", "test_translation.py",
        "novel_engine.cli", "NOVEL_OPERATOR_GUIDE", "ARCHITECTURE.md", "reader-web", "Recovery-Drill-Checklist",
        "Worker-Bounded-Batch-Prompt", "powershell", "npm.cmd", "npx.cmd", "$env:")
LINK = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")
REPO_PATH = re.compile(r"`((?:docs|scripts|tests|novel_engine|prompts|\.agents|00_Config)/[^`<*\s]+)`")


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class GuideTests(unittest.TestCase):
    def test_guides_name_nothing_that_is_gone(self):
        found = [(path.relative_to(ROOT).as_posix(), word) for path in GUIDES
                 for word in GONE if word in text_of(path)]
        self.assertEqual(found, [])

    def test_relative_links_point_at_existing_files(self):
        broken = []
        for path in GUIDES:
            for target in LINK.findall(text_of(path)):
                if "://" in target or target.startswith("mailto:"):
                    continue
                if not (path.parent / target).resolve().exists():
                    broken.append((path.relative_to(ROOT).as_posix(), target))
        self.assertEqual(broken, [])

    def test_every_guide_path_in_backticks_exists(self):
        missing = [(path.relative_to(ROOT).as_posix(), target) for path in GUIDES
                   for target in REPO_PATH.findall(text_of(path)) if not (ROOT / target).exists()]
        self.assertEqual(missing, [])

    def test_skill_guides_do_not_describe_the_old_engine(self):
        found = [(path.relative_to(ROOT).as_posix(), word) for path in SKILLS
                 for word in OLD_ENGINE if word in text_of(path)]
        self.assertEqual(found, [])

    def test_batch_guide_names_the_title_command(self):
        self.assertIn("translate-titles", text_of(
            ROOT / ".agents/skills/novel-verify/references/features/translate-batch.md"))

    def test_the_research_log_format_has_no_windows_commands(self):
        # Its project-name example, novel_pipeline, is the name the existing logs use, so only these are checked.
        text = text_of(ROOT / "RESEARCH_LOG_FORMAT.md")
        self.assertEqual([word for word in WINDOWS if word in text], [])

    def test_guides_state_the_run_rules_the_engine_follows(self):
        operator = text_of(ROOT / "docs/operator-guide.md")
        architecture = text_of(ROOT / "docs/architecture.md")
        repair = text_of(ROOT / ".agents/skills/novel-translation-repair/SKILL.md")
        setup = text_of(ROOT / ".agents/skills/novel-verify/references/features/new-novel-setup.md")
        for guide in (operator, architecture, repair):
            # Every file whose change makes --resume translate again.
            for name in ("providers.yaml", "config.yaml", "style_profiles.yaml", "RESEARCH_PROFILE.yaml"):
                self.assertIn(name, guide)
        for guide in (operator, architecture):
            self.assertIn("[...]", guide)  # the only refinement answer that quarantines a chapter
        self.assertLess(architecture.index("-> stage the candidate"), architecture.index("-> harvest term proposals"))
        self.assertIn("reader.enabled: false", setup)  # an unregistered novel crashes the pilot at Sentinel
        self.assertNotIn("quality or provider failures are recoverable", text_of(ROOT / "HERDR_WORKER_PROTOCOL.md"))

    def test_the_operator_guide_covers_what_stops_a_run(self):
        text = text_of(ROOT / "docs/operator-guide.md")
        for needed in ("translate-titles", "title.json", "lean_run_report.json", "python3 -m novel_engine",
                       "status: approved", "--dry-run"):
            with self.subTest(needed):
                self.assertIn(needed, text)


if __name__ == "__main__":
    unittest.main()
