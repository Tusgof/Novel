"""Read recorded provider calls from a trace directory."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path


TRACE_SCHEMA = "novel.provider-trace.v1"


@dataclass(frozen=True)
class RecordedCall:
    stage: str
    prompt_sha256: str
    stdout: str
    stderr: str
    returncode: int
    recorded_at: str
    chapter_id: str  # "" when the record names no chapter
    provider: str
    model: str
    usage: dict
    provider_metadata: dict
    path: Path

    def raw_usage(self) -> dict:
        """Rebuild what the provider's usage file held before the trace writer split it."""
        raw = dict(self.provider_metadata)
        if self.usage and self.usage != self.provider_metadata:
            raw["usage"] = self.usage
        return raw


def _read_call(path: Path) -> RecordedCall | None:
    """Return the recorded call, or None when the file is not a usable record."""
    try:
        event = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # ValueError covers both bad JSON and bad UTF-8
        return None
    if not isinstance(event, dict) or event.get("schema") != TRACE_SCHEMA:
        return None
    request, response, context = event.get("request"), event.get("response"), event.get("context")
    if not isinstance(request, dict) or not isinstance(response, dict):
        return None
    stage, prompt_sha256 = event.get("stage"), request.get("user_prompt_sha256")
    stdout, returncode, recorded_at = response.get("stdout"), response.get("returncode"), event.get("recorded_at")
    # Without these the record cannot be matched, ordered or answered faithfully.
    if not all(isinstance(value, str) for value in (stage, prompt_sha256, stdout, recorded_at)):
        return None
    if not isinstance(returncode, int):
        return None
    chapter_id = context.get("chapter_id") if isinstance(context, dict) else None
    usage, provider_metadata = response.get("usage"), response.get("provider_metadata")
    return RecordedCall(
        stage=stage,
        prompt_sha256=prompt_sha256,
        stdout=stdout,
        stderr=str(response.get("stderr") or ""),
        returncode=returncode,
        recorded_at=recorded_at,
        chapter_id=str(chapter_id or ""),
        provider=str(event.get("provider") or ""),
        model=str(event.get("model") or ""),
        usage=usage if isinstance(usage, dict) else {},
        provider_metadata=provider_metadata if isinstance(provider_metadata, dict) else {},
        path=path,
    )


def load_recorded_calls(trace_dir: Path, *, chapter_id: str | None = None) -> tuple[list[RecordedCall], int]:
    """Return the calls ordered by recorded_at then file name, and the number of files skipped.

    With ``chapter_id``, a record that names no chapter counts as skipped because
    it cannot be attributed. Records of other chapters are left out uncounted.

    Raises FileNotFoundError when there is no such folder, which an empty one is not.
    """
    if not trace_dir.is_dir():
        raise FileNotFoundError(f"No trace folder: {trace_dir}")
    calls: list[RecordedCall] = []
    skipped = 0
    for path in trace_dir.glob("*.json"):  # Path.glob also matches hidden files
        call = _read_call(path)
        if call is None or (chapter_id is not None and not call.chapter_id):
            skipped += 1
        elif chapter_id is None or call.chapter_id == chapter_id:
            calls.append(call)
    calls.sort(key=lambda call: (call.recorded_at, call.path.name))
    return calls, skipped
