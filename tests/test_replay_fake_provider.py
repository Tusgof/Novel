from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import uuid

from novel_engine.replay.recorded import load_recorded_calls
from novel_engine.replay.fake_provider import ReplayMiss, ReplayProvider
from novel_pipeline.providers.trace import write_provider_trace
from novel_pipeline.types import ProviderResponse


FIRST = "2026-01-01T00:00:01+00:00"
SECOND = "2026-01-01T00:00:02+00:00"


def _record(directory, *, stage, prompt, stdout, returncode=0, at, chapter="ch001"):
    event = {"schema": "novel.provider-trace.v1", "recorded_at": at, "stage": stage,
             "provider": "p", "model": "m", "context": {"chapter_id": chapter},
             "request": {"user_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest()},
             "response": {"stdout": stdout, "stderr": "", "returncode": returncode, "usage": {}}}
    if chapter is None:
        event["context"] = {}
    (directory / f"{at.replace(':', '')}_{uuid.uuid4().hex}.json").write_text(json.dumps(event), encoding="utf-8")


class ReplayProviderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def test_same_prompt_is_answered_in_recorded_order(self):
        _record(self.directory, stage="refinement", prompt="Q", stdout="ok", at=SECOND)
        _record(self.directory, stage="refinement", prompt="Q", stdout="", returncode=1, at=FIRST)
        calls, skipped = load_recorded_calls(self.directory)
        self.assertEqual(skipped, 0)
        self.assertEqual([call.recorded_at for call in calls], [FIRST, SECOND])
        provider = ReplayProvider(calls)
        self.assertEqual(provider.unused(), 2)
        self.assertEqual(provider.answer(stage="refinement", prompt="Q").returncode, 1)
        self.assertEqual(provider.answer(stage="refinement", prompt="Q").stdout, "ok")
        self.assertEqual(provider.unused(), 0)
        self.assertEqual([item["stage"] for item in provider.served], ["refinement", "refinement"])
        with self.assertRaises(ReplayMiss) as caught:
            provider.answer(stage="refinement", prompt="Q")
        self.assertEqual(caught.exception.call_index, 2)

    def test_unknown_prompt_misses_and_poisons_later_calls(self):
        _record(self.directory, stage="refinement", prompt="Q", stdout="ok", at=FIRST)
        calls, _ = load_recorded_calls(self.directory)
        provider = ReplayProvider(calls)
        with self.assertRaises(ReplayMiss) as caught:
            provider.answer(stage="refinement", prompt="changed")
        self.assertEqual(caught.exception.call_index, 0)
        with self.assertRaises(ReplayMiss):
            provider.answer(stage="refinement", prompt="Q")
        self.assertEqual(len(provider.misses), 2)
        self.assertEqual(provider.served, [])
        self.assertEqual(provider.unused(), 1)

    def test_same_prompt_under_another_stage_is_a_miss(self):
        _record(self.directory, stage="refinement", prompt="คำถาม", stdout="ok", at=FIRST)
        calls, _ = load_recorded_calls(self.directory)
        provider = ReplayProvider(calls)
        with self.assertRaises(ReplayMiss) as caught:
            provider.answer(stage="qa", prompt="คำถาม")
        self.assertEqual(caught.exception.stage, "qa")
        self.assertEqual(caught.exception.prompt_sha256, calls[0].prompt_sha256)
        self.assertEqual(ReplayProvider(calls).answer(stage="refinement", prompt="คำถาม").stdout, "ok")

    def test_normalize_is_applied_before_hashing(self):
        _record(self.directory, stage="refinement", prompt="the ring-bearer <REDACTED>", stdout="ok", at=FIRST)
        calls, _ = load_recorded_calls(self.directory)
        provider = ReplayProvider(calls, normalize=lambda text: text.replace("stood", "<REDACTED>"))
        self.assertEqual(provider.answer(stage="refinement", prompt="the ring-bearer stood"), calls[0])
        self.assertEqual(provider.served, [{"stage": "refinement", "prompt_sha256": calls[0].prompt_sha256}])
        with self.assertRaises(ReplayMiss):
            ReplayProvider(calls).answer(stage="refinement", prompt="the ring-bearer stood")

    def test_broken_and_foreign_files_are_skipped_and_counted(self):
        (self.directory / "broken.json").write_text("{", encoding="utf-8")
        (self.directory / "foreign.json").write_text(json.dumps({"schema": "other.v1"}), encoding="utf-8")
        (self.directory / f".usage-{uuid.uuid4().hex}.json").write_text("{}", encoding="utf-8")
        _record(self.directory, stage="refinement", prompt="Q", stdout="ok", at=FIRST)
        calls, skipped = load_recorded_calls(self.directory)
        self.assertEqual((len(calls), skipped), (1, 3))

        # Damage that still parses, or that is not even text, must not crash the reader either.
        (self.directory / "binary.json").write_bytes(b"\xff\xfe\x00")
        (self.directory / "list.json").write_text("[]", encoding="utf-8")
        (self.directory / "partial.json").write_text(
            json.dumps({"schema": "novel.provider-trace.v1", "stage": "refinement"}), encoding="utf-8")
        calls, skipped = load_recorded_calls(self.directory)
        self.assertEqual((len(calls), skipped), (1, 6))

    def test_a_record_that_lacks_one_needed_field_is_skipped(self):
        _record(self.directory, stage="refinement", prompt="Q", stdout="ok", at=FIRST)
        (path,) = self.directory.iterdir()
        complete = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(load_recorded_calls(self.directory)[0]), 1)
        for section, key in ((None, "stage"), (None, "recorded_at"), ("request", "user_prompt_sha256"),
                             ("response", "stdout"), ("response", "returncode")):
            for damage in ("missing", "wrong type"):
                event = json.loads(json.dumps(complete))
                holder = event[section] if section else event
                if damage == "missing":
                    del holder[key]
                else:
                    holder[key] = ["x"]
                path.write_text(json.dumps(event), encoding="utf-8")
                with self.subTest(key=key, damage=damage):
                    self.assertEqual(load_recorded_calls(self.directory), ([], 1))

    def test_a_missing_folder_is_not_an_empty_one(self):
        self.assertEqual(load_recorded_calls(self.directory), ([], 0))
        with self.assertRaises(FileNotFoundError):
            load_recorded_calls(self.directory / "absent")

    def test_raw_usage_rebuilds_what_the_provider_reported(self):
        shapes = {
            "nested": {"usage": {"total_tokens": 7}, "id": "x", "finish_reason": "length"},
            "flat": {"total_tokens": 7, "finish_reason": "length"},
            "none": {},
        }
        for name, usage in shapes.items():
            with self.subTest(name):
                directory = self.directory / name
                write_provider_trace(
                    trace_dir=directory, request=SimpleNamespace(prompt="Q", stage="refinement"), usage=usage,
                    response=ProviderResponse(provider="p", command=(), stdout="ok", stage="refinement"))
                (call,), _ = load_recorded_calls(directory)
                self.assertEqual(call.raw_usage(), usage)

        _record(self.directory, stage="refinement", prompt="Q", stdout="ok", at=FIRST)  # has no provider_metadata
        (call,), _ = load_recorded_calls(self.directory)
        self.assertEqual((call.provider_metadata, call.raw_usage()), ({}, {}))

    def test_chapter_filter_keeps_only_that_chapter(self):
        _record(self.directory, stage="refinement", prompt="Q", stdout="one", at=FIRST, chapter="ch001")
        _record(self.directory, stage="refinement", prompt="Q", stdout="two", at=SECOND, chapter="ch002")
        _record(self.directory, stage="refinement", prompt="Q", stdout="none", at=SECOND, chapter=None)
        calls, skipped = load_recorded_calls(self.directory, chapter_id="ch002")
        self.assertEqual([c.chapter_id for c in calls], ["ch002"])
        self.assertEqual(skipped, 1)  # the record that names no chapter; ch001 is valid, just not asked for
        everything, skipped = load_recorded_calls(self.directory)
        self.assertEqual((sorted(c.chapter_id for c in everything), skipped), (["", "ch001", "ch002"], 0))


if __name__ == "__main__":
    unittest.main()
