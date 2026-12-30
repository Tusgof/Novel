"""Check scripts/openrouter_provider_shim.py without opening a connection."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

from tests.support import load_script


shim = load_script("scripts/openrouter_provider_shim.py")


class OpenRouterShimTests(unittest.TestCase):
    def test_openrouter_shim_sends_reasoning_payload(self):
        """OpenRouter shim can send reasoning options in the request body."""
        captured: dict[str, object] = {}

        class FakeRequest:
            def __init__(self, url, *, data, method, headers):
                captured["url"] = url
                captured["data"] = data
                captured["method"] = method
                captured["headers"] = headers

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self):
                return json.dumps(
                    {"choices": [{"message": {"content": "PASS: ok"}, "finish_reason": "stop"}]}
                ).encode("utf-8")

        with patch.object(shim.urllib.request, "Request", FakeRequest), patch.object(
            shim.urllib.request, "urlopen", return_value=FakeResponse()
        ):
            status, payload, error, retry_after = shim._request_once(
                api_key="test-key",
                model="deepseek/deepseek-v4-flash",
                prompt="ตรวจ QA",
                system_prompt="system",
                max_tokens=1500,
                temperature=0.0,
                timeout=10,
                reasoning_enabled=True,
                reasoning_exclude=True,
                reasoning_effort="medium",
            )

        self.assertEqual(status, 200)
        self.assertEqual(error, "")
        self.assertEqual(retry_after, 0.0)
        self.assertIsNotNone(payload)
        request_payload = json.loads(captured["data"].decode("utf-8"))
        self.assertEqual(request_payload["model"], "deepseek/deepseek-v4-flash")
        self.assertEqual(request_payload["max_tokens"], 1500)
        self.assertEqual(request_payload["reasoning"], {
            "enabled": True,
            "exclude": True,
            "effort": "medium",
        })
        self.assertIn("Authorization", captured["headers"])

        with patch.object(shim.urllib.request, "Request", FakeRequest), patch.object(
            shim.urllib.request, "urlopen", return_value=FakeResponse()
        ):
            shim._request_once(
                api_key="test-key",
                model="deepseek/deepseek-v4-flash-0731",
                prompt="refine",
                system_prompt="system",
                max_tokens=4096,
                temperature=0.1,
                timeout=10,
                reasoning_enabled=False,
                reasoning_exclude=False,
                reasoning_disabled=True,
            )
        normal_payload = json.loads(captured["data"].decode("utf-8"))
        self.assertEqual(normal_payload["reasoning"], {"enabled": False})

    def test_openrouter_shim_retries_empty_response_once_then_succeeds(self):
        """A transient empty completion is retried with the same key and request."""
        responses = [
            (
                200,
                {
                    "choices": [{"message": {"content": ""}, "finish_reason": "stop"}],
                    "usage": {"completion_tokens": 0},
                },
                "",
                0.0,
            ),
            (200, {"choices": [{"message": {"content": "usable output"}}]}, "", 0.0),
        ]
        with patch.object(shim, "_key_candidates", return_value=[shim.KeyCandidate("secret", "process")]), patch.object(
            shim, "_request_once", side_effect=responses
        ) as request_once, patch.object(shim.time, "sleep") as sleep:
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                result = shim.main(["--model", "test-model", "--prompt", "test prompt"])

        self.assertEqual(result, 0)
        self.assertEqual(stdout.getvalue(), "usable output")
        self.assertEqual(request_once.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_openrouter_shim_does_not_retry_permanent_error(self):
        """Permanent request errors remain fail-fast and never expose the API key."""
        with patch.object(shim, "_key_candidates", return_value=[shim.KeyCandidate("secret", "process")]), patch.object(
            shim, "_request_once", return_value=(400, None, "bad request", 0.0)
        ) as request_once:
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                result = shim.main(["--model", "test-model", "--prompt", "test prompt"])

        self.assertEqual(result, 1)
        self.assertEqual(request_once.call_count, 1)
        self.assertIn("bad request", stderr.getvalue())
        self.assertNotIn("secret", stderr.getvalue())

    def test_openrouter_shim_does_not_retry_length_limited_empty_response(self):
        """Token-budget exhaustion is deterministic and must not incur a duplicate call."""
        payload = {
            "choices": [
                {
                    "message": {"content": ""},
                    "finish_reason": "length",
                    "native_finish_reason": "length",
                }
            ],
            "usage": {"completion_tokens": 1500},
        }
        with patch.object(shim, "_key_candidates", return_value=[shim.KeyCandidate("secret", "process")]), patch.object(
            shim, "_request_once", return_value=(200, payload, "", 0.0)
        ) as request_once, patch.object(shim.time, "sleep") as sleep:
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                result = shim.main(["--model", "test-model", "--prompt", "test prompt"])

        self.assertEqual(result, 1)
        self.assertEqual(request_once.call_count, 1)
        sleep.assert_not_called()
        self.assertIn("finish_reason=length", stderr.getvalue())
        self.assertIn("completion_tokens=1500", stderr.getvalue())

    def test_openrouter_shim_honors_retry_after_header(self):
        """Admission-control retries wait for the provider's requested delay."""
        responses = [
            (429, None, "could not verify available credits", 10.0),
            (200, {"choices": [{"message": {"content": "usable output"}}]}, "", 0.0),
        ]
        with patch.object(shim, "_key_candidates", return_value=[shim.KeyCandidate("secret", "process")]), patch.object(
            shim, "_request_once", side_effect=responses
        ) as request_once, patch.object(shim.time, "sleep") as sleep:
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                result = shim.main(["--model", "test-model", "--prompt", "test prompt"])

        self.assertEqual(result, 0)
        self.assertEqual(stdout.getvalue(), "usable output")
        self.assertEqual(request_once.call_count, 2)
        sleep.assert_called_once_with(10.0)


if __name__ == "__main__":
    unittest.main()
