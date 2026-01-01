"""Worker process for executing background jobs."""

from __future__ import annotations

import asyncio
import json
import logging
import signal
from datetime import datetime
from typing import TYPE_CHECKING, Any

from surdantic.worker.context import WorkerContext
from surdantic.worker.decorator import get_worker_registry
from surdantic.worker.queue import Queue

if TYPE_CHECKING:
    from surdantic.config import SurdanticConfig
    from surdantic.db import SurrealClient

logger = logging.getLogger(__name__)


class WorkerProcess:
    """Process for executing background jobs.

    This class runs in a separate process and polls the job queue
    for work to execute.
    """

    def __init__(
        self,
        db: "SurrealClient",
        config: "SurdanticConfig",
        queues: list[str] | None = None,
        concurrency: int = 4,
    ) -> None:
        """Initialize the worker process.

        Args:
            db: SurrealDB client
            config: Surdantic configuration
            queues: List of queues to process
            concurrency: Maximum concurrent jobs
        """
        self.db = db
        self.config = config
        self.queues = queues or config.worker_queues
        self.concurrency = concurrency or config.worker_concurrency
        self.poll_interval = config.worker_poll_interval

        self.queue = Queue(db)
        self._running = False
        self._semaphore: asyncio.Semaphore | None = None
        self._tasks: set[asyncio.Task[Any]] = set()

    async def start(self) -> None:
        """Start the worker process."""
        logger.info(
            f"Starting worker process (queues={self.queues}, concurrency={self.concurrency})"
        )

        # Initialize queue table
        await self.queue.initialize()

        # Reschedule any stale jobs from previous runs
        await self.queue.reschedule_stale()

        self._running = True
        self._semaphore = asyncio.Semaphore(self.concurrency)

        # Main loop
        while self._running:
            try:
                # Try to get a job
                job = await self.queue.dequeue(self.queues)

                if job:
                    # Create task for this job
                    task = asyncio.create_task(self._execute_job(job))
                    self._tasks.add(task)
                    task.add_done_callback(self._tasks.discard)
                else:
                    # No jobs available, wait before polling again
                    await asyncio.sleep(self.poll_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Worker error: {e}")
                await asyncio.sleep(self.poll_interval)

        # Wait for running jobs to complete
        if self._tasks:
            logger.info(f"Waiting for {len(self._tasks)} jobs to complete...")
            await asyncio.gather(*self._tasks, return_exceptions=True)

        logger.info("Worker process stopped")

    async def stop(self) -> None:
        """Stop the worker process gracefully."""
        logger.info("Stopping worker process...")
        self._running = False

    async def _execute_job(self, job: dict[str, Any]) -> None:
        """Execute a single job.

        Args:
            job: Job data from the queue
        """
        job_id = job.get("id", "unknown")
        job_name = job.get("name", "unknown")
        args_json = job.get("args", "{}")

        logger.info(f"Executing job {job_name} ({job_id})")

        # Acquire semaphore to limit concurrency
        assert self._semaphore is not None
        async with self._semaphore:
            try:
                # Get worker function
                registry = get_worker_registry()
                if job_name not in registry:
                    raise ValueError(f"Unknown job: {job_name}")

                func, config = registry[job_name]

                # Parse arguments
                try:
                    args = json.loads(args_json)
                except json.JSONDecodeError:
                    args = {}

                # Create context
                ctx = WorkerContext(
                    db=self.db,
                    queue=self.queue,
                    settings=self.config,
                    job_id=job_id,
                    job_name=job_name,
                    attempt=job.get("attempts", 1),
                    max_attempts=job.get("max_attempts", 1),
                )

                # Execute with timeout
                timeout = config.timeout or 300
                try:
                    await asyncio.wait_for(
                        func(ctx, **args),
                        timeout=timeout,
                    )
                except asyncio.TimeoutError:
                    raise TimeoutError(f"Job timed out after {timeout}s")

                # Mark as completed
                await self.queue.complete(job_id)
                logger.info(f"Completed job {job_name} ({job_id})")

            except Exception as e:
                logger.error(f"Job {job_name} ({job_id}) failed: {e}")

                # Determine if we should retry
                registry = get_worker_registry()
                config = registry.get(job_name, (None, None))[1]
                should_retry = config and config.retry > 0
                retry_delay = config.retry_delay if config else 60

                await self.queue.fail(
                    job_id,
                    str(e),
                    retry=should_retry,
                    retry_delay=retry_delay,
                )

    def run(self) -> None:
        """Run the worker process synchronously.

        This is the main entry point when running as a standalone process.
        """
        # Set up signal handlers
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        def handle_signal(sig: int, frame: Any) -> None:
            logger.info(f"Received signal {sig}, shutting down...")
            loop.create_task(self.stop())

        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)

        try:
            # Connect to database
            loop.run_until_complete(self.db.connect())

            # Start worker
            loop.run_until_complete(self.start())
        except KeyboardInterrupt:
            logger.info("Worker interrupted")
        finally:
            loop.run_until_complete(self.db.disconnect())
            loop.close()


class SchedulerProcess:
    """Process for running scheduled/periodic jobs.

    This runs alongside the worker process and enqueues scheduled
    jobs at their configured times.
    """

    def __init__(
        self,
        queue: Queue,
        config: "SurdanticConfig",
    ) -> None:
        self.queue = queue
        self.config = config
        self._running = False
        self._last_runs: dict[str, datetime] = {}

    async def start(self) -> None:
        """Start the scheduler."""
        logger.info("Starting scheduler process")
        self._running = True

        while self._running:
            try:
                await self._check_scheduled_jobs()
                await asyncio.sleep(60)  # Check every minute
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scheduler error: {e}")
                await asyncio.sleep(60)

        logger.info("Scheduler process stopped")

    async def stop(self) -> None:
        """Stop the scheduler."""
        self._running = False

    async def _check_scheduled_jobs(self) -> None:
        """Check and enqueue scheduled jobs."""
        from surdantic.worker.decorator import get_worker_registry

        registry = get_worker_registry()
        now = datetime.now()

        for name, (func, config) in registry.items():
            # Check cron jobs
            if config.cron:
                if self._should_run_cron(name, config.cron, now):
                    await self.queue.enqueue(name, queue=config.queue)
                    self._last_runs[name] = now
                    logger.info(f"Enqueued scheduled job {name}")

            # Check interval jobs
            if config.every:
                last_run = self._last_runs.get(name)
                if not last_run or (now - last_run) >= config.every:
                    await self.queue.enqueue(name, queue=config.queue)
                    self._last_runs[name] = now
                    logger.info(f"Enqueued periodic job {name}")

    def _should_run_cron(self, name: str, cron: str, now: datetime) -> bool:
        """Check if a cron job should run.

        Args:
            name: Job name
            cron: Cron expression
            now: Current time

        Returns:
            True if job should run
        """
        # Simple cron parsing (minute, hour, day, month, weekday)
        # For production, use a proper cron library like croniter
        parts = cron.split()
        if len(parts) != 5:
            return False

        minute, hour, day, month, weekday = parts

        def matches(field: str, value: int) -> bool:
            if field == "*":
                return True
            if field.isdigit():
                return int(field) == value
            if "/" in field:
                _, step = field.split("/")
                return value % int(step) == 0
            return False

        if not matches(minute, now.minute):
            return False
        if not matches(hour, now.hour):
            return False
        if not matches(day, now.day):
            return False
        if not matches(month, now.month):
            return False
        if not matches(weekday, now.weekday()):
            return False

        # Don't run twice in the same minute
        last_run = self._last_runs.get(name)
        if last_run and (now - last_run).total_seconds() < 60:
            return False

        return True
