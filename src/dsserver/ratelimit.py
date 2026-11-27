from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

WINDOW_SECONDS = 60.0


@dataclass(frozen=True)
class RateLimit:
    """A per-model admission ceiling over a rolling one-minute window."""

    rpm: int
    tpm: int


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str | None = None
    retry_after: int = 0
    limit: RateLimit | None = None


@dataclass
class _Bucket:
    events: deque[tuple[float, int]] = field(default_factory=deque)


class RateLimiter:
    """Sliding-window admission control, keyed by model.

    `admit` is synchronous and contains no await: checking and recording happen
    as one atomic step, so concurrent requests cannot race past a ceiling.
    """

    def __init__(
        self,
        limits: dict[str, RateLimit],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limits = dict(limits)
        self._clock = clock
        self._buckets: dict[str, _Bucket] = {}

    @staticmethod
    def resolve_model(model: str | None, limits: dict[str, RateLimit]) -> str | None:
        if not model:
            return None
        if model in limits:
            return model
        for key in sorted(limits, key=len, reverse=True):
            if model.endswith(":" + key) or model.endswith("/" + key):
                return key
        return None

    def admit(self, model: str | None, input_tokens: int | None) -> Decision:
        key = self.resolve_model(model, self._limits)
        if key is None:
            return Decision(allowed=True)

        limit = self._limits[key]
        now = self._clock()
        events = self._buckets.setdefault(key, _Bucket()).events
        cutoff = now - WINDOW_SECONDS
        while events and events[0][0] <= cutoff:
            events.popleft()

        if len(events) + 1 > limit.rpm:
            return Decision(False, "rpm", self._retry_after(events, now), limit)
        if input_tokens is not None and sum(value for _, value in events) + input_tokens > limit.tpm:
            return Decision(False, "tpm", self._retry_after(events, now), limit)

        events.append((now, input_tokens or 0))
        return Decision(allowed=True)

    @staticmethod
    def _retry_after(events: deque[tuple[float, int]], now: float) -> int:
        if not events:
            return 1
        return max(1, math.ceil(events[0][0] + WINDOW_SECONDS - now))
