"""Replay one recorded chapter through an engine inside a sandbox."""

from __future__ import annotations

from contextlib import ExitStack, redirect_stdout
from dataclasses import asdict, dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
from unittest.mock import patch

from novel_engine.replay.engines import EngineHandle
from novel_engine.replay.fake_provider import RealProviderCallAttempted, ReplayProvider
from novel_engine.replay.recorded import load_recorded_calls
from novel_engine.replay.sandbox import Sandbox


@dataclass
class ChapterOutcome:
    novel_id: str
    run_id: str
    chapter_id: str
    engine: str
    inputs: str
    replayable: bool = False
    reason: str = ""  # why the chapter is not replayable
    status: str = ""
    error: str = ""
    sentinel_counts: dict = field(default_factory=dict)
    served: list[dict] = field(default_factory=list)
    staged_sha256: str = ""
    unused_records: int = 0
    skipped_records: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


class _RealCallGuard:
    """Refuse real calls, and count them because the engine may swallow the refusal."""

    def __init__(self) -> None:
        self.attempts = 0

    def refuse(self, *_args, **_kwargs):
        self.attempts += 1
        raise RealProviderCallAttempted("A replay must not reach a real provider.")


def _replayed_run(engine: EngineHandle, provider: ReplayProvider, served: list[dict]):
    """Return a stand-in for ProviderRunner.run that answers from the recording."""

    def run(self, request, *, check=False):
        call = provider.answer(stage=request.stage, prompt=request.prompt)
        model = request.model or self.spec.default_model
        system_prompt = engine.providers_module.extract_system_prompt(tuple(self.spec.extra_args))
        served.append({
            **provider.served[-1],
            "provider": self.spec.name,
            "model": model,
            "system_prompt_sha256": hashlib.sha256(system_prompt.encode("utf-8")).hexdigest(),
        })
        response = engine.response_cls(
            provider=self.spec.name,
            model=model,
            stage=request.stage,
            command=("replay",),
            stdout=call.stdout,
            stderr=call.stderr,
            returncode=call.returncode,
            usage=call.raw_usage(),
        )
        if check and response.returncode != 0:
            raise engine.execution_error_cls(response)
        return response

    return run


def _run_engine(
    engine: EngineHandle, sandbox: Sandbox, argv: list[str], run, guard: _RealCallGuard, log_path: Path,
) -> BaseException | None:
    """Run the engine with every way out replaced, and return what it raised."""
    providers = engine.providers_module
    with ExitStack() as stack, log_path.open("w", encoding="utf-8") as log:
        stack.enter_context(patch.dict(os.environ))  # restores the environment on exit
        stack.enter_context(patch.object(engine.runner_cls, "run", run))
        stack.enter_context(patch.object(providers, "_run_provider_process", guard.refuse))
        # Any other runner would start a process or open a connection of its own.
        stack.enter_context(patch.object(subprocess.Popen, "__init__", guard.refuse))
        for function in ("system", "posix_spawn", "posix_spawnp"):
            stack.enter_context(patch.object(os, function, guard.refuse))
        for method in ("connect", "connect_ex", "sendto", "sendmsg"):
            stack.enter_context(patch.object(socket.socket, method, guard.refuse))
        stack.enter_context(patch.object(socket, "getaddrinfo", guard.refuse))
        stack.enter_context(patch.object(providers.time, "sleep", lambda _seconds: None))
        stack.enter_context(patch.object(engine.shared_root_owner, engine.shared_root_attr, sandbox.root))
        stack.enter_context(redirect_stdout(log))
        try:
            engine.main(argv)
        except (Exception, SystemExit) as exc:  # argparse reports bad arguments with SystemExit
            return exc
    return None


def require_safe_name(name: str) -> None:
    """Raise ValueError unless the name can stand for one folder and nothing else."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):  # the engine's own rule for run IDs
        raise ValueError(f"Not a single safe directory name: {name!r}")


def _checkpoint_dir(sandbox: Sandbox, run_id: str, chapter_id: str) -> Path:
    """Return the replay's checkpoint folder, which gets deleted, so it must lie inside the sandbox."""
    for name in (run_id, chapter_id):
        require_safe_name(name)
    runs_dir = sandbox.novel_root.resolve() / "04_Work" / "_lean_runs"
    checkpoint_dir = (runs_dir / f"{run_id}--{chapter_id}").resolve()
    if checkpoint_dir.parent != runs_dir:
        raise ValueError(f"Checkpoint folder is outside the sandbox: {checkpoint_dir}")
    return checkpoint_dir


def _read_result(checkpoint_dir: Path) -> dict:
    """Return the chapter's entry in the run report, or the report itself when it is blocked or has none."""
    report_path = checkpoint_dir / "lean_run_report.json"
    if not report_path.is_file():
        return {}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    # A blocked run explains itself only on the report; the chapter may still read "staged".
    return report if report["status"] == "blocked" or not report["chapters"] else report["chapters"][0]


def _unreplayable_reason(
    guard: _RealCallGuard, provider: ReplayProvider, raised: BaseException | None, result: dict,
) -> str:
    if guard.attempts:
        return "real_call_attempted"
    if provider.misses:
        first = provider.misses[0]
        return f"prompt_mismatch:{first['stage']}#{first['call_index']}"
    if raised is not None:
        return f"engine_error:{type(raised).__name__}"
    if result.get("status") == "blocked":
        return f"engine_blocked:{result['error'].partition(':')[0]}"
    return ""


def replay_chapter(
    *,
    engine: EngineHandle,
    sandbox: Sandbox,
    trace_dir: Path,
    run_id: str,
    chapter_id: str,
    novel_id: str,
    out_dir: Path,
) -> ChapterOutcome:
    """Replay the chapter and write chapter.json, engine.log and any staged.md to ``out_dir``.

    Raises ValueError, before touching any file, when an ID is not a safe directory name.
    """
    checkpoint_dir = _checkpoint_dir(sandbox, run_id, chapter_id)
    outcome = ChapterOutcome(
        novel_id=novel_id, run_id=run_id, chapter_id=chapter_id, engine=engine.name, inputs=sandbox.inputs)
    out_dir.mkdir(parents=True, exist_ok=True)
    outcome_path, staged_copy, log_path = (out_dir / name for name in ("chapter.json", "staged.md", "engine.log"))
    for path in (outcome_path, staged_copy, log_path):
        path.unlink(missing_ok=True)

    calls, reason_without_calls = [], "no_trace_records"
    try:
        calls, outcome.skipped_records = load_recorded_calls(trace_dir, chapter_id=chapter_id)
    except FileNotFoundError:
        reason_without_calls = "no_trace_folder"
    if calls:
        provider, guard = ReplayProvider(calls, normalize=engine.redact), _RealCallGuard()
        if checkpoint_dir.exists():
            shutil.rmtree(checkpoint_dir)  # an earlier replay's result must not be read as this one's
        argv = ["--config", str(sandbox.config_path), "--chapters", chapter_id, "--run-id", run_id,
                "--mode", "production", "--checkpoint-dir", str(checkpoint_dir)]
        raised = _run_engine(
            engine, sandbox, argv, _replayed_run(engine, provider, outcome.served), guard, log_path)

        result = _read_result(checkpoint_dir)
        outcome.reason = _unreplayable_reason(guard, provider, raised, result)
        outcome.replayable = not outcome.reason
        outcome.unused_records = provider.unused()
        outcome.status = result.get("status", "")
        error = f"{type(raised).__name__}: {raised}" if raised is not None else result.get("error", "")
        outcome.error = error.replace(str(sandbox.root), "<WS>")
        outcome.sentinel_counts = (result.get("sentinel") or {}).get("counts", {})
        staged = checkpoint_dir / "_staged_output" / chapter_id / f"{chapter_id}.md"
        if staged.is_file():
            shutil.copyfile(staged, staged_copy)
            outcome.staged_sha256 = hashlib.sha256(staged_copy.read_bytes()).hexdigest()
    else:
        outcome.reason = reason_without_calls

    outcome_path.write_text(
        json.dumps(outcome.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return outcome
