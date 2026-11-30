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
        events = self._bucket_events(key)
        if len(events) + 1 > limit.rpm:
            retry_after = self._retry_after(events, self._clock(), input_tokens, limit)
            return Decision(False, "rpm", retry_after, limit)
        if input_tokens is not None and sum(value for _, value in events) + input_tokens > limit.tpm:
            retry_after = self._retry_after(events, self._clock(), input_tokens, limit)
            return Decision(False, "tpm", retry_after, limit)

        events.append((self._clock(), input_tokens or 0))
        return Decision(allowed=True)

    def _bucket_events(self, key: str) -> deque[tuple[float, int]]:
        """Return a bucket's events with expired entries removed."""
        events = self._buckets.setdefault(key, _Bucket()).events
        cutoff = self._clock() - WINDOW_SECONDS
        while events and events[0][0] <= cutoff:
            events.popleft()
        return events

    def headroom(self, model: str | None) -> tuple[int, int]:
        """Remaining (tpm, rpm) capacity in the current window.

        Used by Pool routing to prefer the member with most room. Unlike
        `admit` this is read-only: it never appends an event.
        """
        key = self.resolve_model(model, self._limits)
        if key is None:
            return (0, 0)
        limit = self._limits[key]
        events = self._bucket_events(key)
        return (limit.tpm - sum(value for _, value in events), limit.rpm - len(events))

    @staticmethod
    def _retry_after(
        events: deque[tuple[float, int]],
        now: float,
        input_tokens: int | None,
        limit: RateLimit,
    ) -> int:
        """Wait until the window can actually admit this request.

        Expiring only the oldest event is not enough: on a large request the
        remaining events can still exceed the TPM ceiling. Walk the prefix of
        events that must leave, and take the first point where both the RPM and
        TPM checks would pass.
        """
        if not events:
            return 1
        need = input_tokens or 0
        total = sum(value for _, value in events)
        running = 0
        for count, (timestamp, value) in enumerate(events, start=1):
            running += value
            remaining = total - running
            if len(events) - count + 1 > limit.rpm:
                continue
            if remaining + need > limit.tpm:
                continue
            return max(1, math.ceil(timestamp + WINDOW_SECONDS - now))
        # Even an empty window cannot fit this request: wait a full window.
        return math.ceil(WINDOW_SECONDS)
