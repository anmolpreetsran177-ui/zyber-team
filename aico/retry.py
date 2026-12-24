"""Retry helpers with exponential backoff."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import TypeVar

from aico.logutil import get_logger

T = TypeVar("T")
log = get_logger("aico.retry")


class RetryError(RuntimeError):
    pass


def retry_call(
    fn: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay: float = 0.4,
    max_delay: float = 8.0,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
    what: str = "operation",
) -> T:
    last_error: BaseException | None = None
    tries = max(1, attempts)
    for attempt in range(1, tries + 1):
        try:
            return fn()
        except retry_on as exc:
            last_error = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if isinstance(status, int) and 400 <= status < 500 and status != 429:
                break
            if attempt >= tries:
                break
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            delay += random.uniform(0, 0.2)
            log.warning(
                "%s failed on attempt %s/%s: %s; retrying in %.2fs",
                what,
                attempt,
                tries,
                exc,
                delay,
            )
            time.sleep(delay)
    raise RetryError(f"{what} failed after {tries} attempts: {last_error}") from last_error
