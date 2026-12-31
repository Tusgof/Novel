"""Check scripts/opencode_provider_shim.py on written answers; no test starts OpenCode."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.support import ROOT, load_script


SHIM = ROOT / "scripts/opencode_provider_shim.py"
shim = load_script("scripts/opencode_provider_shim.py")
HAIKU = "opencode-go/claude-haiku-5-5"
DEEPSEEK = "opencode-go/deepseek-v4.1-flash"


def response(text="ข้อความไทย", reason="stop"):
    return "\n".join(json.dumps(event, ensure_ascii=False) for event in [
        {"type": "step_start", "part": {}},
        {"type": "reasoning", "part": {"text": "private reasoning"}},
        {"type": "text", "part": {"text": text}},
        {"type": "step_finish", "part": {
            "reason": reason, "tokens": {"input": 10, "output": 4}, "cost": 0,
        }},
    ])


class OpenCodeProviderTests(unittest.TestCase):
    def test_shim_loads_when_the_old_engine_cannot_be_imported(self):
        code = (
            "import sys, runpy; sys.modules['novel_pipeline'] = None; "
            f"runpy.run_path({str(SHIM)!r}, run_name='shim_under_test')"
        )
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shim_finds_the_engine_from_any_folder(self):
        # -S hides an installed novel_engine, so only the helper's own path setup can find it.
        env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
        with tempfile.TemporaryDirectory() as elsewhere:
            result = subprocess.run(
                [sys.executable, "-S", str(SHIM), "--help"], capture_output=True, text=True, cwd=elsewhere, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_requires_approved_models_and_exact_supported_variants(self):
        for model in (f"{HAIKU}#low", f"{HAIKU}#high", f"{DEEPSEEK}#high", f"{DEEPSEEK}#max"):
            shim.validate_model(model)
        for model in (HAIKU, f"{DEEPSEEK}#medium", "opencode/claude-haiku-5-5#low", "opencode-go/gemini-3.8-flash#low"):
            with self.subTest(model=model), self.assertRaises(ValueError):
                shim.validate_model(model)

    def test_only_complete_assistant_text_is_returned(self):
        text, finish = shim.parse_response(response())
        self.assertEqual(text, "ข้อความไทย")
        self.assertEqual(finish["reason"], "stop")
        for reason in ("length", "tool-calls", "content-filter", "error", "unknown"):
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                shim.parse_response(response(reason=reason))

    def test_rejects_empty_malformed_missing_finish_and_tool_events(self):
        for stream in (response(text=""), "not JSON", '{"type":"text","part":{"text":"partial"}}', response() + '\n{"type":"tool_use"}', response() + '\n{"type":"error"}'):
            with self.subTest(stream=stream), self.assertRaises(ValueError):
                shim.parse_response(stream)

    def test_transport_uses_stdin_private_server_and_isolated_tool_denied_agent(self):
        observed = {}

        def transport(**kwargs):
            observed.update(kwargs)
            config = json.loads((kwargs["cwd"] / "opencode.json").read_text(encoding="utf-8"))
            self.assertEqual(config["agents"]["novel-stage"]["permissions"], [
                {"action": "*", "resource": "*", "effect": "deny"},
            ])
            self.assertFalse(config["warming"])
            return 0, response(), ""

        output = io.StringIO()
        with patch.object(shim.shutil, "which", return_value="opencode"), patch.object(
            shim, "_run_provider_process", side_effect=transport
        ), patch.object(shim.sys, "stdin", io.StringIO("source text")), contextlib.redirect_stdout(output):
            self.assertEqual(shim.main(["-m", f"{HAIKU}#low"]), 0)
        self.assertEqual(output.getvalue(), "ข้อความไทย")
        self.assertEqual(observed["stdin_input"], "source text")
        self.assertNotIn("source text", observed["command"])
        self.assertIn("--standalone", observed["command"])
        self.assertNotEqual(observed["cwd"], Path.cwd())
        self.assertFalse(observed["cwd"].exists())

    def test_failure_does_not_emit_partial_text(self):
        for code, stream in ((0, response(reason="length")), (124, response()), (1, response())):
            output = io.StringIO()
            with patch.object(shim.shutil, "which", return_value="opencode"), patch.object(
                shim, "_run_provider_process", return_value=(code, stream, "transport failed")
            ), patch.object(shim.sys, "stdin", io.StringIO("source")), contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                self.assertNotEqual(shim.main(["-m", f"{HAIKU}#low"]), 0)
            self.assertEqual(output.getvalue(), "")

    def test_usage_preserves_native_counters_without_claiming_free_usage(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "usage.json"
            with patch.dict(os.environ, {"NOVEL_PIPELINE_PROVIDER_USAGE_FILE": str(target)}):
                shim.write_usage({"reason": "stop", "tokens": {"input": 10}, "cost": 0}, f"{HAIKU}#low")
            usage = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(usage["opencode_tokens"], {"input": 10})
            self.assertNotIn("cost", usage)
            self.assertEqual(usage["cost_status"], "go_allowance_not_reported")


if __name__ == "__main__":
    unittest.main()
