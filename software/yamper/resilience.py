"""Small retry helper with explicit backoff.

Callers pass network operations that already carry explicit timeouts, and get
one retry with exponential backoff (attempts=2 means one retry).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def with_retry(
    operation: Callable[[], T],
    *,
    attempts: int = 2,
    backoff: float = 0.5,
    sleep: Callable[[float], None] | None = None,
    should_retry: Callable[[BaseException], bool] | None = None,
) -> T:
    sleep_fn = time.sleep if sleep is None else sleep
    total_attempts = max(1, int(attempts))
    last_error: BaseException | None = None

    for attempt in range(1, total_attempts + 1):
        try:
            return operation()
        except BaseException as exc:  # noqa: BLE001 - re-raised after retries
            last_error = exc
            if should_retry is not None and not should_retry(exc):
                raise
            if attempt >= total_attempts:
                break
            sleep_fn(backoff * (2 ** (attempt - 1)))

    assert last_error is not None
    raise last_error
