"""Check the new engine's provider runner, response classifier and trace writer."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch

from novel_engine.providers import base as new_base
from novel_engine.providers.base import (
    ProviderOutputError,
    ProviderRunner,
    classify_provider_response,
    ensure_provider_response,
)
from novel_engine.providers.trace import redact_secrets, write_provider_trace
from novel_engine.types import ProviderRequest, ProviderResponse, ProviderSpec
from novel_pipeline import types as old_types
from novel_pipeline.providers import base as old_base


def _response(**fields) -> ProviderResponse:
    return ProviderResponse(**{"provider": "test", "command": (), "stdout": "", **fields})


class ProviderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()

    def test_new_and_old_build_the_same_command(self):
        for transport, expected in (
            ("argv", ["tool", "--fast", "--extra", "-p", "สวัสดี", "--model", "m"]),
            ("stdin", ["tool", "--fast", "--extra", "-p", "--model", "m"]),
        ):
            with self.subTest(transport=transport):
                spec = {"name": "demo", "executable": ("tool",), "extra_args": ("--fast",),
                        "prompt_transport": transport}
                request = {"prompt": "สวัสดี", "model": "m", "extra_args": ("--extra",)}
                new = new_base.ProviderRunner(ProviderSpec(**spec)).build_command(ProviderRequest(**request))
                old = old_base.ProviderRunner(old_types.ProviderSpec(**spec)).build_command(
                    old_types.ProviderRequest(**request))
                self.assertEqual(new, old)
                self.assertEqual(new, expected)

    def test_new_and_old_classify_responses_the_same(self):
        for fields, expected in (
            ({"stdout": ""}, "empty_stdout"),
            ({"stdout": "", "returncode": 1}, "nonzero_exit"),
            ({"stdout": "", "returncode": 124}, "timeout"),
            ({"stdout": "ข้อความไทย"}, ""),
        ):
            with self.subTest(fields=fields):
                values = {"provider": "demo", "command": (), **fields}
                new = new_base.classify_provider_response(ProviderResponse(**values))
                old = old_base.classify_provider_response(old_types.ProviderResponse(**values))
                self.assertEqual(new, old)
                self.assertEqual(new, expected)

    def test_run_writes_a_v1_trace_record(self):
        spec = ProviderSpec(
            name="upper", prompt_flag=None, prompt_position="positional", prompt_transport="stdin",
            executable=(sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"))
        response = ProviderRunner(spec).run(
            ProviderRequest(prompt="hello", stage="refinement", trace_dir=self.tmp))
        self.assertEqual(response.returncode, 0, response.stderr)
        [path] = self.tmp.iterdir()  # the temporary usage file must be gone
        event = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(event["schema"], "novel.provider-trace.v1")
        self.assertEqual(event["request"]["user_prompt_sha256"], hashlib.sha256(b"hello").hexdigest())
        self.assertEqual(event["response"]["stdout"].strip(), "HELLO")

    def test_retry_follows_the_configured_failure_kinds(self):
        failed = _response(stderr="429 too many requests", returncode=1)
        succeeded = _response(stdout="second")
        for kinds, expected, calls in ((("quota",), succeeded, 2), (("timeout",), failed, 1)):
            with self.subTest(kinds=kinds):
                spec = ProviderSpec(name="test", executable=("test",), retry_max_attempts=2,
                                    retry_initial_delay_seconds=5, retry_failure_kinds=kinds)
                with patch.object(ProviderRunner, "run", side_effect=[failed, succeeded]) as run, \
                     patch.object(new_base.time, "sleep", lambda _seconds: None):
                    response = ProviderRunner(spec).run_with_retry(ProviderRequest(prompt="test"))
                self.assertEqual(run.call_count, calls)
                self.assertIs(response, expected)


class PortedProviderTests(unittest.TestCase):
    """Tests the old engine already had, pointed at the new one."""

    def _run_with_retry(self, responses, *, spec, **options):
        runner = ProviderRunner(ProviderSpec(name="test", executable=("test",), **spec))
        with patch("novel_engine.providers.base.ProviderRunner.run", side_effect=responses) as run, \
             patch("time.sleep") as sleep:
            response = runner.run_with_retry(
                ProviderRequest(prompt="test", provider="test"), require_stdout=True, **options)
        return response, run, sleep

    def test_retry_quota_success(self):
        response, run, sleep = self._run_with_retry(
            [_response(stderr="429 no capacity available"), _response(stdout="usable output")],
            spec={"retry_max_attempts": 2, "retry_failure_kinds": ("quota",)})
        sleep.assert_not_called()  # the initial delay is 0
        self.assertEqual(run.call_count, 2)
        self.assertEqual(response.stdout, "usable output")
        self.assertEqual(response.returncode, 0)

    def test_retry_auth_not_retried(self):
        response, run, sleep = self._run_with_retry(
            [_response(stderr="unauthorized")],
            spec={"retry_max_attempts": 2, "retry_failure_kinds": ("quota",)})
        sleep.assert_not_called()
        run.assert_called_once()
        self.assertEqual(response.stderr, "unauthorized")

    def test_retry_auth_nonzero_not_retried(self):
        response, run, sleep = self._run_with_retry(
            [_response(stderr="unauthorized", returncode=1)],
            spec={"retry_max_attempts": 2, "retry_failure_kinds": ("quota",)}, retry_on_nonzero=True)
        sleep.assert_not_called()
        run.assert_called_once()
        self.assertEqual(response.stderr, "unauthorized")

    def test_retry_backoff_delay(self):
        response, run, sleep = self._run_with_retry(
            [_response(stderr="quota"), _response(stderr="quota"), _response(stdout="success")],
            spec={"retry_max_attempts": 3, "retry_initial_delay_seconds": 2.0,
                  "retry_backoff_multiplier": 2.0, "retry_failure_kinds": ("quota",)})
        sleep.assert_has_calls([call(2.0), call(4.0)])
        self.assertEqual(run.call_count, 3)
        self.assertEqual(response.stdout, "success")

    def test_retry_nonzero_exit_with_retry_on_nonzero(self):
        response, run, sleep = self._run_with_retry(
            [_response(stderr="some error", returncode=1), _response(stdout="ok")],
            spec={"retry_max_attempts": 2, "retry_failure_kinds": ()}, retry_on_nonzero=True)
        sleep.assert_not_called()
        self.assertEqual(run.call_count, 2)
        self.assertEqual(response.stdout, "ok")

    def test_provider_success_can_report_no_unauthorized_additions(self):
        response = _response(stdout=(
            "PASS: The translation preserves the source without omissions "
            "or unauthorized additions."
        ))
        self.assertEqual(classify_provider_response(response), "")

    def test_classify_command_too_long(self):
        for stderr, returncode in (
            ("The command line is too long.", 1),
            ("Command line would exceed safe Windows length (estimated 25000 chars > limit 24000). "
             "Configure prompt_transport: stdin or reduce prompt size.", 126),
            ("argument list too long", 1),
        ):
            with self.subTest(stderr=stderr):
                response = _response(stderr=stderr, returncode=returncode)
                self.assertEqual(classify_provider_response(response), "command_too_long")

    def test_provider_partial_output_finish_reason_is_rejected(self):
        response = _response(
            stdout="partial translation",
            usage={"finish_reason": "length", "native_finish_reason": "length"})
        self.assertEqual(classify_provider_response(response), "truncated_output")
        with self.assertRaises(ProviderOutputError) as caught:
            ensure_provider_response(response)
        self.assertIn("truncated_output", str(caught.exception))
        self.assertIn("finish_reason=length", str(caught.exception))

    def test_stdin_providers_not_blocked(self):
        spec = ProviderSpec(
            name="claude", executable=("claude",), prompt_flag="-p", prompt_position="flag",
            prompt_transport="stdin", model_flag="--model", default_model="sonnet", max_command_chars=1000)
        request = ProviderRequest(prompt="x" * 2000, provider="claude", stage="refinement", model="sonnet")
        with patch("novel_engine.providers.base._run_provider_process",
                   return_value=(0, "mock output", "")) as process:
            response = ProviderRunner(spec).run(request, check=False)
        process.assert_called_once()
        self.assertEqual(process.call_args.kwargs["stdin_input"], request.prompt)
        self.assertIn("-p", process.call_args.kwargs["command"])
        self.assertNotIn(request.prompt, process.call_args.kwargs["command"])
        self.assertEqual(response.returncode, 0)

    def test_codex_stdin_command_shape_for_refinement_fallback(self):
        executable = "C:" + r"\tools\codex.cmd"
        spec = ProviderSpec.from_mapping("codex", {
            "executable": [executable, "exec"], "prompt_flag": "-", "prompt_position": "positional",
            "prompt_transport": "stdin", "model_flag": "-m", "model_position": "before_prompt",
            "extra_args": ["--skip-git-repo-check", "--cd", "D:" + r"\Fixture\Deep Sea Embers",
                           "--sandbox", "read-only"]})
        command = spec.build_command(ProviderRequest(prompt="refine this", model="gpt-5.4"))
        self.assertEqual(command[:2], [executable, "exec"])
        self.assertEqual(command[-3:], ["-m", "gpt-5.4", "-"])
        self.assertIn("--sandbox", command)
        self.assertIn("read-only", command)

    def test_provider_timeout_is_classified_and_process_tree_cleaned(self):
        spec = ProviderSpec(
            name="slow_provider", executable=(sys.executable, "-c", "import time; time.sleep(5)"),
            prompt_transport="stdin", timeout_seconds=0.2)
        response = ProviderRunner(spec).run(
            ProviderRequest(prompt="hello", provider="slow_provider", stage="qa_judge", timeout_seconds=0.2),
            check=False)
        self.assertEqual(response.returncode, 124)
        self.assertEqual(classify_provider_response(response), "timeout")

    def test_provider_trace_captures_full_prompt_response_and_redacts_secret(self):
        request = ProviderRequest(
            prompt="Translate trace-secret-value faithfully.", provider="openrouter",
            stage="literal_translation", model="test-model",
            trace_context={"run_id": "trace-test", "chapter_id": "ch001"})
        response = ProviderResponse(
            provider="openrouter", command=("python", "shim"), stdout="ผลลัพธ์ trace-secret-value",
            model="test-model", stage="literal_translation", returncode=0)
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.dict(os.environ, {"NOVEL_TRACE_TEST_API_KEY": "trace-secret-value"}):
            path = write_provider_trace(
                trace_dir=Path(temp_dir), request=request, response=response,
                usage={"usage": {"prompt_tokens": 10, "completion_tokens": 5}, "id": "trace-id"},
                system_prompt="Return only the requested output.")
            self.assertTrue(path is not None and path.exists())
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["context"]["chapter_id"], "ch001")
            self.assertEqual(payload["request"]["user_prompt"], "Translate <NOVEL_TRACE_TEST_API_KEY> faithfully.")
            self.assertEqual(payload["response"]["stdout"], "ผลลัพธ์ <NOVEL_TRACE_TEST_API_KEY>")
            self.assertEqual(payload["response"]["usage"]["completion_tokens"], 5)
            self.assertEqual(payload["response"]["provider_metadata"]["id"], "trace-id")
            self.assertEqual(
                redact_secrets("https://openrouter.ai/workspaces/default/keys/secret-id"), "<OPENROUTER_URL>")
            self.assertIn("<REDACTED>", redact_secrets('{"user_id":"user_123"}'))


if __name__ == "__main__":
    unittest.main()
