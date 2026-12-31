"""Check which raw Sentinel reports Git keeps in the top-level report folder.

A raw report stays tracked only when a tracked file cites it as evidence.
The rest live in the ignored 07_Reports/archive/ folder on the owner's machine.
"""

from __future__ import annotations

from collections import Counter
import fnmatch
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tests.support import ROOT


RAW_REPORT = re.compile(r"^sentinel_quality_.*_\d{8}_\d{6}(_\d+)?\.(md|json)$")
CITATION = re.compile(r"sentinel_quality_[A-Za-z0-9_.\-*]+")
NOT_CITING = ("docs/superpowers/", "MoonRead/content/")
# A checkpoint in Infinite Regressor Stories cites these as a range ("ch016 ... through the ch020 report"),
# which no pattern can read, so they are kept by name.
CITED_AS_A_RANGE = tuple(
    f"sentinel_quality_lean-IRS-LEAN-CONTINUE-20261004-v1-ch016-020-ch{chapter:03d}_20261003_{time}"
    for chapter, time in ((17, "183723"), (18, "183723"), (19, "183723"), (20, "183724")))


def tracked_files(root: Path) -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
    return listed.decode("utf-8").split("\0")[:-1]


def is_raw_report(name: str) -> bool:
    return "07_Reports" in Path(name).parts and RAW_REPORT.match(Path(name).name) is not None


def tracked_raw_reports(root: Path) -> list[str]:
    """Return the tracked raw reports that sit directly in the top-level 07_Reports folder."""
    return [name for name in tracked_files(root)
            if name.startswith("07_Reports/") and name.count("/") == 1 and is_raw_report(name)]


def cited_stems(root: Path, candidates: list[str] | None = None) -> set[str]:
    """Return the names, without extension, of the top-level raw reports that a tracked file cites.

    A raw report in a novel's own folder counts as a citing file; a top-level one does not,
    or the reports would keep each other. `candidates` replaces the tracked list, for a what-if.
    """
    top_level = set(tracked_raw_reports(root))
    citations: set[str] = set(CITED_AS_A_RANGE)
    for name in tracked_files(root):
        if name in top_level or name.startswith(NOT_CITING):
            continue
        try:
            citations.update(CITATION.findall((root / name).read_text(encoding="utf-8")))
        except (UnicodeDecodeError, OSError):
            continue
    exact = {citation for citation in citations if "*" not in citation}
    patterns = {citation for citation in citations if "*" in citation}
    cited = set()
    for name in (sorted(top_level) if candidates is None else candidates):
        file_name, stem = Path(name).name, Path(name).stem
        if (any(citation == stem or citation.startswith(stem + ".") for citation in exact)
                or any(fnmatch.fnmatchcase(file_name, pattern) or fnmatch.fnmatchcase(file_name, pattern + "*")
                       for pattern in patterns)):
            cited.add(stem)
    return cited


class RawReportTests(unittest.TestCase):
    def test_every_tracked_raw_report_at_the_top_level_is_cited(self):
        raw = tracked_raw_reports(ROOT)
        cited = cited_stems(ROOT)
        uncited = sorted(name for name in raw if Path(name).stem not in cited)
        self.assertEqual(uncited, [])
        self.assertEqual(len(raw), 168)

    def test_a_report_nothing_cites_is_not_counted_as_cited(self):
        # Built from parts: written whole, this file would itself cite the name.
        invented = "07_Reports/" + "_".join(("sentinel", "quality", "invented-scope", "20000101", "000000.md"))
        self.assertEqual(cited_stems(ROOT, [invented]), set())

    def test_kept_reports_come_in_pairs(self):
        stems = Counter(Path(name).stem for name in tracked_raw_reports(ROOT))
        self.assertEqual({stem for stem, count in stems.items() if count != 2}, set())

    def test_a_wildcard_citation_keeps_every_match(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "07_Reports").mkdir()
            stems = ("sentinel_quality_a_one_20260101_000000", "sentinel_quality_a_two_20260102_000000_123456",
                     "sentinel_quality_b_20260103_000000", "sentinel_quality_c_20260104_000000")
            for stem in stems:
                for extension in ("md", "json"):
                    (root / "07_Reports" / f"{stem}.{extension}").write_text("evidence", encoding="utf-8")
            (root / "notes.md").write_text(
                "See sentinel_quality_a_* and `sentinel_quality_b_20260103_000000`.", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)

            self.assertEqual(cited_stems(root), set(stems[:3]))


if __name__ == "__main__":
    unittest.main()
