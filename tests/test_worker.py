"""Tests for the worker system."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from surdantic.worker.decorator import worker, get_worker_registry, WorkerConfig
from surdantic.worker.context import WorkerContext
from surdantic.worker.queue import Queue


class TestWorkerDecorator:
    """Tests for the worker decorator."""

    def test_basic_decorator(self):
        """Test basic worker decorator."""

        @worker("test_job")
        async def test_job(ctx, value: int):
            return value * 2

        registry = get_worker_registry()
        assert "test_job" in registry

        func, config = registry["test_job"]
        assert config.name == "test_job"
        assert config.queue == "default"

    def test_decorator_with_options(self):
        """Test worker decorator with options."""

        @worker("complex_job", queue="priority", retry=3, timeout=600)
        async def complex_job(ctx, data: dict):
            pass

        registry = get_worker_registry()
        func, config = registry["complex_job"]

        assert config.queue == "priority"
        assert config.retry == 3
        assert config.timeout == 600

    def test_decorator_without_name(self):
        """Test worker decorator without explicit name."""

        @worker
        async def my_task(ctx):
            pass

        registry = get_worker_registry()
        assert "my_task" in registry

    def test_unique_job(self):
        """Test unique job configuration."""

        @worker("unique_job", unique=True)
        async def unique_job(ctx):
            pass

        registry = get_worker_registry()
        func, config = registry["unique_job"]
        assert config.unique is True


class TestScheduledWorker:
    """Tests for scheduled workers."""

    def test_cron_scheduled(self):
        """Test cron-scheduled worker."""

        @worker.scheduled(cron="0 0 * * *")
        async def daily_job(ctx):
            pass

        registry = get_worker_registry()
        func, config = registry["daily_job"]
        assert config.cron == "0 0 * * *"

    def test_interval_scheduled(self):
        """Test interval-scheduled worker."""
        from datetime import timedelta

        @worker.scheduled(every=timedelta(hours=1))
        async def hourly_job(ctx):
            pass

        registry = get_worker_registry()
        func, config = registry["hourly_job"]
        assert config.every == timedelta(hours=1)


class TestWorkerContext:
    """Tests for WorkerContext."""

    def test_context_properties(self):
        """Test context properties."""
        db = MagicMock()
        queue = MagicMock()

        ctx = WorkerContext(
            db=db,
            queue=queue,
            job_id="job:123",
            job_name="test_job",
            attempt=1,
            max_attempts=3,
        )

        assert ctx.job_id == "job:123"
        assert ctx.job_name == "test_job"
        assert ctx.attempt == 1
        assert ctx.max_attempts == 3

    def test_logger(self):
        """Test logger access."""
        ctx = WorkerContext(
            db=MagicMock(),
            queue=MagicMock(),
            job_name="test_job",
        )

        log = ctx.log
        assert log is not None
        assert "test_job" in log.name

    @pytest.mark.asyncio
    async def test_enqueue(self):
        """Test enqueueing from within a worker."""
        queue = MagicMock()
        queue.enqueue = AsyncMock(return_value="job:new")

        ctx = WorkerContext(
            db=MagicMock(),
            queue=queue,
        )

        job_id = await ctx.enqueue("other_job", value=42)

        queue.enqueue.assert_called_once_with(
            "other_job",
            delay=None,
            priority=0,
            value=42,
        )


class TestQueue:
    """Tests for the job queue."""

    @pytest.fixture
    def mock_db(self):
        """Create mock database."""
        db = MagicMock()
        db.query = AsyncMock(return_value=[])
        db.create = AsyncMock(return_value={"id": "job:123"})
        db.select = AsyncMock(return_value={})
        db.merge = AsyncMock()
        return db

    @pytest.fixture
    def queue(self, mock_db):
        """Create queue instance."""
        return Queue(mock_db)

    @pytest.mark.asyncio
    async def test_enqueue(self, queue, mock_db):
        """Test enqueueing a job."""
        job_id = await queue.enqueue("test_job", value=42)

        assert job_id.startswith(Queue.TABLE_NAME)
        mock_db.create.assert_called_once()

    @pytest.mark.asyncio
    async def test_enqueue_with_delay(self, queue, mock_db):
        """Test enqueueing with delay."""
        job_id = await queue.enqueue("delayed_job", delay=60)

        mock_db.create.assert_called_once()
        call_args = mock_db.create.call_args
        job_data = call_args[0][1]
        assert job_data["scheduled_at"] is not None

    @pytest.mark.asyncio
    async def test_initialize(self, queue, mock_db):
        """Test queue initialization."""
        await queue.initialize()

        mock_db.query.assert_called_once()
        call_args = mock_db.query.call_args[0][0]
        assert "DEFINE TABLE" in call_args

    @pytest.mark.asyncio
    async def test_complete(self, queue, mock_db):
        """Test marking job as completed."""
        await queue.complete("job:123")

        mock_db.merge.assert_called_once()
        call_args = mock_db.merge.call_args
        assert call_args[0][1]["status"] == "completed"

    @pytest.mark.asyncio
    async def test_fail_with_retry(self, queue, mock_db):
        """Test failing a job with retry."""
        mock_db.select.return_value = {
            "attempts": 1,
            "max_attempts": 3,
        }

        await queue.fail("job:123", "Error occurred", retry=True)

        mock_db.merge.assert_called_once()
        call_args = mock_db.merge.call_args
        assert call_args[0][1]["status"] == "pending"

    @pytest.mark.asyncio
    async def test_fail_without_retry(self, queue, mock_db):
        """Test failing a job without retry."""
        mock_db.select.return_value = {
            "attempts": 3,
            "max_attempts": 3,
        }

        await queue.fail("job:123", "Error occurred", retry=True)

        mock_db.merge.assert_called_once()
        call_args = mock_db.merge.call_args
        assert call_args[0][1]["status"] == "failed"

    @pytest.mark.asyncio
    async def test_cancel(self, queue, mock_db):
        """Test canceling a job."""
        mock_db.query.return_value = [{"id": "job:123", "status": "cancelled"}]

        result = await queue.cancel("job:123")

        assert result is True
