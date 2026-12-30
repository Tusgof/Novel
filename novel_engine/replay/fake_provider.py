"""Answer prompts from recorded calls instead of a provider."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable
import hashlib

from novel_engine.replay.recorded import RecordedCall


class ReplayMiss(RuntimeError):
    """No recorded answer can be given for a prompt."""

    def __init__(self, *, stage: str, prompt_sha256: str, call_index: int) -> None:
        super().__init__(f"No recorded answer for {stage} call #{call_index} (prompt sha256 {prompt_sha256})")
        self.stage = stage
        self.prompt_sha256 = prompt_sha256
        self.call_index = call_index


class RealProviderCallAttempted(RuntimeError):
    """The engine tried to reach a real provider during a replay."""


class ReplayProvider:
    """Serve recorded calls by (stage, prompt hash), each key in the order given.

    The first miss ends the replay: every later call misses too, because the
    engine may catch the error and carry on through a fallback route.
    ``call_index`` is the zero-based position among all calls asked so far.

    ``normalize`` is applied to each prompt before hashing. The trace writer
    hashes prompts after redacting secrets, so pass the same redaction here.
    """

    def __init__(self, calls: list[RecordedCall], *, normalize: Callable[[str], str] | None = None) -> None:
        self._normalize = normalize
        self._queues: dict[tuple[str, str], deque[RecordedCall]] = defaultdict(deque)
        for call in calls:
            self._queues[call.stage, call.prompt_sha256].append(call)
        self.served: list[dict] = []
        self.misses: list[dict] = []

    def answer(self, *, stage: str, prompt: str) -> RecordedCall:
        if self._normalize is not None:
            prompt = self._normalize(prompt)
        prompt_sha256 = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        queue = self._queues.get((stage, prompt_sha256))
        if self.misses or not queue:
            miss = {
                "stage": stage,
                "prompt_sha256": prompt_sha256,
                "call_index": len(self.served) + len(self.misses),
            }
            self.misses.append(miss)
            raise ReplayMiss(**miss)
        self.served.append({"stage": stage, "prompt_sha256": prompt_sha256})
        return queue.popleft()

    def unused(self) -> int:
        """Return how many recorded calls have not been served."""
        return sum(len(queue) for queue in self._queues.values())
