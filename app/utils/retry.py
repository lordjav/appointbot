"""Retry decorator with exponential backoff for API calls."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import ParamSpec, TypeVar

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)

P = ParamSpec("P")
T = TypeVar("T")


class RetryableError(Exception):
    """Base exception for retryable errors."""


class APITimeoutError(RetryableError):
    """API timeout error."""


class APIServerError(RetryableError):
    """API server error (5xx)."""


def is_retryable_exception(exception: BaseException) -> bool:
    """
    Check if an exception is retryable.

    Retryable exceptions:
    - 5xx HTTP status codes
    - Connection timeouts
    - Network errors
    """
    if isinstance(exception, (APITimeoutError, APIServerError)):
        return True

    if isinstance(exception, httpx.TimeoutException):
        return True

    if isinstance(exception, httpx.HTTPStatusError):
        return exception.response.status_code >= 500

    return False


# Synchronous retry decorator
sync_retry = retry(
    retry=retry_if_exception_type((RetryableError, httpx.TimeoutException, httpx.HTTPStatusError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    reraise=True,
)


# Async retry decorator
async_retry = retry(
    retry=retry_if_exception_type((RetryableError, httpx.TimeoutException, httpx.HTTPStatusError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    reraise=True,
)


def retry_on_failure(
    max_attempts: int = 3,
    min_wait: float = 1.0,
    max_wait: float = 10.0,
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    """
    Async retry decorator with configurable parameters.

    Args:
        max_attempts: Maximum number of retry attempts
        min_wait: Minimum wait time between retries (seconds)
        max_wait: Maximum wait time between retries (seconds)

    Returns:
        Decorated async function with retry logic
    """

    def decorator(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        @wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            last_exception: Exception | None = None

            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except (httpx.TimeoutException, httpx.HTTPStatusError) as e:
                    # Check if retryable
                    if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500:
                        raise  # Don't retry 4xx errors

                    last_exception = e
                    if attempt < max_attempts:
                        wait_time = min(max_wait, min_wait * (2 ** (attempt - 1)))
                        logger.warning(
                            "Attempt %d/%d failed for %s: %s. Retrying in %.1fs",
                            attempt,
                            max_attempts,
                            func.__name__,
                            str(e),
                            wait_time,
                        )
                        await asyncio.sleep(wait_time)
                    else:
                        logger.error(
                            "All %d attempts failed for %s: %s",
                            max_attempts,
                            func.__name__,
                            str(e),
                        )
                except Exception:
                    # Non-retryable exception
                    raise

            # This should not happen, but just in case
            if last_exception:
                raise last_exception
            msg = f"Unexpected state in retry_on_failure for {func.__name__}"
            raise RuntimeError(msg)

        return wrapper

    return decorator


async def check_response(response: httpx.Response) -> None:
    """
    Check HTTP response and raise appropriate exception.

    Args:
        response: HTTP response to check

    Raises:
        APIServerError: For 5xx status codes
        httpx.HTTPStatusError: For other error codes
    """
    if response.status_code >= 500:
        msg = f"Server error: {response.status_code}"
        raise APIServerError(msg)
    response.raise_for_status()
