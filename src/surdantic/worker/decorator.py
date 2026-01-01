"""Worker decorator for defining background jobs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable


@dataclass
class WorkerConfig:
    """Configuration for a worker function."""

    name: str
    queue: str = "default"
    retry: int = 0
    retry_delay: int = 60
    timeout: int = 300
    unique: bool = False
    rate_limit: str | None = None
    cron: str | None = None
    every: timedelta | None = None


# Global registry of worker functions
_worker_registry: dict[str, tuple[Callable, WorkerConfig]] = {}


def get_worker_registry() -> dict[str, tuple[Callable, WorkerConfig]]:
    """Get the global worker registry."""
    return _worker_registry


def worker(
    name: str | Callable | None = None,
    *,
    queue: str = "default",
    retry: int = 0,
    retry_delay: int = 60,
    timeout: int = 300,
    unique: bool = False,
    rate_limit: str | None = None,
) -> Callable:
    """Decorator to register a function as a background worker.

    Can be used with or without arguments:

        @worker("send_email")
        async def send_email(ctx, to: str, subject: str):
            ...

        @worker
        async def process_data(ctx, data: dict):
            ...

        @worker("resize_image", queue="media", retry=3, timeout=600)
        async def resize_image(ctx, image_id: str):
            ...

    Args:
        name: Job name (defaults to function name)
        queue: Queue to process this job on
        retry: Number of retry attempts on failure
        retry_delay: Delay between retries in seconds
        timeout: Maximum execution time in seconds
        unique: Prevent duplicate jobs with same arguments
        rate_limit: Rate limit string (e.g., "10/minute")

    Returns:
        Decorated function
    """

    def decorator(func: Callable) -> Callable:
        job_name = name if isinstance(name, str) else func.__name__

        config = WorkerConfig(
            name=job_name,
            queue=queue,
            retry=retry,
            retry_delay=retry_delay,
            timeout=timeout,
            unique=unique,
            rate_limit=rate_limit,
        )

        # Register the worker
        _worker_registry[job_name] = (func, config)

        # Store config on the function for introspection
        func._worker_config = config  # type: ignore

        return func

    # Handle @worker without parentheses
    if callable(name):
        func = name
        name = func.__name__
        return decorator(func)

    return decorator


class WorkerScheduler:
    """Methods for scheduled workers."""

    @staticmethod
    def scheduled(
        *,
        cron: str | None = None,
        every: timedelta | None = None,
        queue: str = "default",
    ) -> Callable:
        """Decorator for scheduled/periodic workers.

        Args:
            cron: Cron expression (e.g., "0 0 * * *" for daily at midnight)
            every: Run every timedelta (e.g., timedelta(hours=1))
            queue: Queue to process on

        Returns:
            Decorated function

        Usage:
            @worker.scheduled(cron="0 0 * * *")
            async def daily_cleanup(ctx):
                ...

            @worker.scheduled(every=timedelta(hours=1))
            async def hourly_check(ctx):
                ...
        """
        if not cron and not every:
            raise ValueError("Either 'cron' or 'every' must be specified")

        def decorator(func: Callable) -> Callable:
            job_name = func.__name__

            config = WorkerConfig(
                name=job_name,
                queue=queue,
                cron=cron,
                every=every,
            )

            # Register the scheduled worker
            _worker_registry[job_name] = (func, config)

            # Store config on function
            func._worker_config = config  # type: ignore

            return func

        return decorator


# Attach scheduler methods to worker decorator
worker.scheduled = WorkerScheduler.scheduled  # type: ignore
