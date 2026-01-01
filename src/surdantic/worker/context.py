"""Worker context for background jobs."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from surdantic.db import SurrealClient
    from surdantic.worker.queue import Queue


@dataclass
class WorkerContext:
    """Context passed to worker functions.

    Provides access to database, queue, logging, and job metadata.
    """

    db: "SurrealClient"
    queue: "Queue"
    settings: Any = None
    job_id: str | None = None
    job_name: str | None = None
    attempt: int = 1
    max_attempts: int = 1
    extra: dict[str, Any] = field(default_factory=dict)

    # Logger for this job
    _logger: logging.Logger | None = None

    @property
    def log(self) -> logging.Logger:
        """Get logger for this job."""
        if self._logger is None:
            name = f"surdantic.worker.{self.job_name or 'unknown'}"
            self._logger = logging.getLogger(name)
        return self._logger

    def progress(self, value: float, message: str = "") -> None:
        """Update job progress (0.0 to 1.0).

        Args:
            value: Progress value from 0.0 to 1.0
            message: Optional progress message
        """
        # This would update the job record in the database
        # For now, just log it
        self.log.info(f"Progress: {value:.0%} - {message}")

    async def enqueue(
        self,
        job_name: str,
        *,
        delay: int | None = None,
        priority: int = 0,
        **kwargs: Any,
    ) -> str:
        """Enqueue another job from within a worker.

        Args:
            job_name: Name of the job to enqueue
            delay: Optional delay in seconds
            priority: Job priority (higher = more important)
            **kwargs: Job arguments

        Returns:
            Job ID
        """
        return await self.queue.enqueue(
            job_name,
            delay=delay,
            priority=priority,
            **kwargs,
        )
