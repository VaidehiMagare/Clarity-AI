"""Thread-safe, in-memory sliding-window rate limiter."""

import math
import time

from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    """Outcome of a rate-limit decision."""

    allowed: bool
    remaining: int
    retry_after: int


class SlidingWindowRateLimiter:
    """Track requests within a rolling time window."""

    def __init__(
        self,
        window_seconds: int = 60,
        max_keys: int = 10000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:

        if window_seconds <= 0:
            raise ValueError(
                "Window duration must be positive."
            )

        if max_keys <= 0:
            raise ValueError(
                "Maximum key count must be positive."
            )

        self.window_seconds = window_seconds
        self.max_keys = max_keys

        # A monotonic clock is unaffected by system time changes.
        self._clock = clock

        # Keys are ordered by their latest accepted request.
        self._requests: OrderedDict[
            str, deque[float]
        ] = OrderedDict()

        # Keep request evaluation and recording atomic.
        self._lock = Lock()

    def _remove_expired_keys(
        self,
        cutoff: float,
    ) -> None:
        """Remove identities whose entire window has expired."""

        while self._requests:

            oldest_key = next(iter(self._requests))

            timestamps = self._requests[oldest_key]

            if timestamps[-1] > cutoff:
                break

            self._requests.popitem(last=False)

    def check(
        self,
        key: str,
        limit: int,
    ) -> RateLimitResult:
        """Evaluate and record one request atomically."""

        if not key or not key.strip():
            raise ValueError(
                "A rate-limit key is required."
            )

        if limit <= 0:
            raise ValueError(
                "Request limit must be positive."
            )

        with self._lock:

            now = self._clock()

            cutoff = now - self.window_seconds

            # Remove completely inactive identities.
            self._remove_expired_keys(cutoff)

            timestamps = self._requests.get(key)

            if timestamps is None:

                # Preserve existing quotas when capacity is reached.
                if len(self._requests) >= self.max_keys:

                    oldest = next(
                        iter(self._requests.values())
                    )

                    retry_after = max(
                        1,
                        math.ceil(
                            oldest[-1]
                            + self.window_seconds
                            - now
                        ),
                    )

                    return RateLimitResult(
                        allowed=False,
                        remaining=0,
                        retry_after=retry_after,
                    )

                timestamps = deque()

                self._requests[key] = timestamps

            # Remove requests outside the sliding window.
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            # Reject requests exceeding the configured quota.
            if len(timestamps) >= limit:

                retry_after = max(
                    1,
                    math.ceil(
                        timestamps[len(timestamps) - limit]
                        + self.window_seconds
                        - now
                    ),
                )

                return RateLimitResult(
                    allowed=False,
                    remaining=0,
                    retry_after=retry_after,
                )

            # Record only accepted requests.
            timestamps.append(now)

            self._requests.move_to_end(key)

            return RateLimitResult(
                allowed=True,
                remaining=limit - len(timestamps),
                retry_after=0,
            )

    def clear(self) -> None:
        """Remove request history for isolated tests."""

        with self._lock:
            self._requests.clear()

    @property
    def active_keys(self) -> int:
        """Return the number of active identities."""

        with self._lock:

            self._remove_expired_keys(
                self._clock() - self.window_seconds
            )

            return len(self._requests)