"""SurrealDB-based job queue for Surdantic."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from surdantic.db import SurrealClient

logger = logging.getLogger(__name__)


class Queue:
    """SurrealDB-based job queue.

    Jobs are stored in a SurrealDB table with the following structure:
    - id: unique job ID
    - name: job name (corresponds to @worker decorator)
    - args: JSON-encoded job arguments
    - queue: queue name
    - status: pending, running, completed, failed
    - priority: job priority (higher = processed first)
    - attempts: number of execution attempts
    - max_attempts: maximum retry attempts
    - scheduled_at: when the job should run
    - started_at: when execution started
    - completed_at: when execution finished
    - error: error message if failed
    - created_at: when job was created
    """

    TABLE_NAME = "_surdantic_jobs"

    def __init__(self, db: "SurrealClient") -> None:
        self.db = db

    async def initialize(self) -> None:
        """Initialize the job queue table."""
        await self.db.query(f"""
            DEFINE TABLE {self.TABLE_NAME} SCHEMALESS;
            DEFINE INDEX idx_queue_status ON {self.TABLE_NAME} FIELDS queue, status;
            DEFINE INDEX idx_scheduled ON {self.TABLE_NAME} FIELDS scheduled_at;
            DEFINE INDEX idx_priority ON {self.TABLE_NAME} FIELDS priority;
        """)
        logger.info(f"Initialized job queue table: {self.TABLE_NAME}")

    async def enqueue(
        self,
        name: str,
        *,
        queue: str = "default",
        delay: int | timedelta | None = None,
        priority: int = 0,
        max_attempts: int = 1,
        **kwargs: Any,
    ) -> str:
        """Enqueue a job for background processing.

        Args:
            name: Job name (must match a @worker decorated function)
            queue: Queue to add the job to
            delay: Optional delay before processing (seconds or timedelta)
            priority: Job priority (higher = processed first)
            max_attempts: Maximum number of retry attempts
            **kwargs: Arguments to pass to the job function

        Returns:
            Job ID
        """
        job_id = str(uuid.uuid4())

        scheduled_at = datetime.now()
        if delay:
            if isinstance(delay, timedelta):
                scheduled_at = datetime.now() + delay
            else:
                scheduled_at = datetime.now() + timedelta(seconds=delay)

        job_data = {
            "name": name,
            "args": json.dumps(kwargs, default=str),
            "queue": queue,
            "status": "pending",
            "priority": priority,
            "attempts": 0,
            "max_attempts": max_attempts,
            "scheduled_at": scheduled_at.isoformat(),
            "started_at": None,
            "completed_at": None,
            "error": None,
            "created_at": datetime.now().isoformat(),
        }

        await self.db.create(self.TABLE_NAME, job_data, record_id=job_id)
        logger.debug(f"Enqueued job {name} with ID {job_id}")

        return f"{self.TABLE_NAME}:{job_id}"

    async def dequeue(
        self,
        queues: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Get the next job to process.

        Args:
            queues: List of queues to check (defaults to ["default"])

        Returns:
            Job data or None if no jobs available
        """
        queues = queues or ["default"]
        queue_list = ", ".join(f"'{q}'" for q in queues)

        # Find and atomically claim a job
        # Get jobs that are pending and scheduled to run now or earlier
        sql = f"""
            UPDATE {self.TABLE_NAME}
            SET status = 'running', started_at = time::now(), attempts = attempts + 1
            WHERE status = 'pending'
                AND queue IN [{queue_list}]
                AND (scheduled_at IS NONE OR scheduled_at <= time::now())
            ORDER BY priority DESC, scheduled_at ASC
            LIMIT 1
            RETURN AFTER
        """

        results = await self.db.query(sql)
        if results and isinstance(results[0], dict):
            return results[0]

        return None

    async def complete(self, job_id: str) -> None:
        """Mark a job as completed.

        Args:
            job_id: Job ID
        """
        await self.db.merge(job_id, {
            "status": "completed",
            "completed_at": datetime.now().isoformat(),
        })
        logger.debug(f"Completed job {job_id}")

    async def fail(
        self,
        job_id: str,
        error: str,
        retry: bool = False,
        retry_delay: int = 60,
    ) -> None:
        """Mark a job as failed.

        Args:
            job_id: Job ID
            error: Error message
            retry: Whether to retry the job
            retry_delay: Delay before retry in seconds
        """
        # Get current job state
        job = await self.db.select(job_id)
        if not job:
            return

        attempts = job.get("attempts", 1) if isinstance(job, dict) else 1
        max_attempts = job.get("max_attempts", 1) if isinstance(job, dict) else 1

        if retry and attempts < max_attempts:
            # Schedule retry
            scheduled_at = datetime.now() + timedelta(seconds=retry_delay)
            await self.db.merge(job_id, {
                "status": "pending",
                "scheduled_at": scheduled_at.isoformat(),
                "error": error,
            })
            logger.info(f"Job {job_id} will retry in {retry_delay}s (attempt {attempts}/{max_attempts})")
        else:
            # Mark as failed
            await self.db.merge(job_id, {
                "status": "failed",
                "completed_at": datetime.now().isoformat(),
                "error": error,
            })
            logger.warning(f"Job {job_id} failed: {error}")

    async def get_pending_count(self, queue: str = "default") -> int:
        """Get number of pending jobs in a queue.

        Args:
            queue: Queue name

        Returns:
            Number of pending jobs
        """
        sql = f"""
            SELECT count() FROM {self.TABLE_NAME}
            WHERE queue = $queue AND status = 'pending'
            GROUP ALL
        """
        results = await self.db.query(sql, {"queue": queue})
        if results and isinstance(results[0], dict):
            return results[0].get("count", 0)
        return 0

    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        """Get job details.

        Args:
            job_id: Job ID

        Returns:
            Job data or None
        """
        result = await self.db.select(job_id)
        if isinstance(result, dict):
            return result
        return None

    async def cancel(self, job_id: str) -> bool:
        """Cancel a pending job.

        Args:
            job_id: Job ID

        Returns:
            True if cancelled, False if already running/completed
        """
        # Only cancel if still pending
        sql = f"""
            UPDATE {self.TABLE_NAME}
            SET status = 'cancelled', completed_at = time::now()
            WHERE id = $job_id AND status = 'pending'
            RETURN AFTER
        """
        results = await self.db.query(sql, {"job_id": job_id})
        return bool(results)

    async def cleanup(self, older_than_days: int = 7) -> int:
        """Clean up old completed/failed jobs.

        Args:
            older_than_days: Delete jobs older than this many days

        Returns:
            Number of deleted jobs
        """
        cutoff = datetime.now() - timedelta(days=older_than_days)
        sql = f"""
            DELETE FROM {self.TABLE_NAME}
            WHERE status IN ['completed', 'failed', 'cancelled']
                AND completed_at < $cutoff
        """
        results = await self.db.query(sql, {"cutoff": cutoff.isoformat()})
        count = len(results) if isinstance(results, list) else 0
        logger.info(f"Cleaned up {count} old jobs")
        return count

    async def reschedule_stale(self, stale_after_seconds: int = 3600) -> int:
        """Reschedule jobs stuck in 'running' state.

        Args:
            stale_after_seconds: Consider running jobs stale after this many seconds

        Returns:
            Number of rescheduled jobs
        """
        cutoff = datetime.now() - timedelta(seconds=stale_after_seconds)
        sql = f"""
            UPDATE {self.TABLE_NAME}
            SET status = 'pending', scheduled_at = time::now()
            WHERE status = 'running' AND started_at < $cutoff
            RETURN AFTER
        """
        results = await self.db.query(sql, {"cutoff": cutoff.isoformat()})
        count = len(results) if isinstance(results, list) else 0
        if count:
            logger.info(f"Rescheduled {count} stale jobs")
        return count
