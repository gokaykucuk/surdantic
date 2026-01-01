# Background Workers

Surdantic includes a distributed job queue for background task processing.

## Defining Workers

Use the `@worker` decorator:

```python
from surdantic import worker

@worker("send_email")
async def send_email(ctx, to: str, subject: str, body: str):
    """Send an email in the background."""
    await email_service.send(to=to, subject=subject, body=body)
    ctx.log.info(f"Sent email to {to}")
```

## Configuration Options

```python
@worker(
    "process_upload",
    queue="uploads",     # Queue name (default: "default")
    retry=3,             # Max retry attempts
    retry_delay=60,      # Delay between retries (seconds)
    timeout=300,         # Execution timeout (seconds)
    unique=True,         # Prevent duplicate jobs
    rate_limit=10,       # Max jobs per minute
)
async def process_upload(ctx, file_id: str):
    """Process an uploaded file."""
    ...
```

## Enqueueing Jobs

### From Request Context

```python
@Post.on_create
async def on_post_created(post: Post, ctx=None):
    if ctx and ctx.queue:
        await ctx.queue.enqueue("notify_subscribers", post_id=post.id)
```

### Directly

```python
from surdantic import Queue

queue = Queue(db)
await queue.enqueue(
    "send_email",
    to="user@example.com",
    subject="Welcome!",
    body="Hello...",
    delay=60,        # Delay 60 seconds
    priority=10,     # Higher = processed first
)
```

## Worker Context

Workers receive a `WorkerContext`:

```python
@worker("my_job")
async def my_job(ctx):
    # Database access
    records = await ctx.db.query("SELECT * FROM posts")
    
    # Enqueue another job
    await ctx.enqueue("follow_up_job")
    
    # Logging
    ctx.log.info("Processing...")
    
    # Job metadata
    print(ctx.job_id)       # Current job ID
    print(ctx.attempt)      # Current attempt (1, 2, 3...)
    print(ctx.max_attempts) # Max retries
```

## Scheduled Jobs

### Cron-Style

```python
@worker.scheduled(cron="0 9 * * *")  # Every day at 9 AM
async def daily_report(ctx):
    """Generate and send daily report."""
    ...

@worker.scheduled(cron="*/5 * * * *")  # Every 5 minutes
async def check_metrics(ctx):
    """Check system metrics."""
    ...
```

### Interval-Based

```python
from datetime import timedelta

@worker.scheduled(every=timedelta(hours=1))
async def hourly_cleanup(ctx):
    """Run hourly cleanup."""
    ...
```

## Running Workers

### CLI

```bash
# Run workers for default queue
surdantic worker main:app

# Specify queues
surdantic worker main:app --queues default,priority,emails

# Set concurrency
surdantic worker main:app --concurrency 8
```

### Programmatically

```python
from surdantic.worker import WorkerProcess

worker = WorkerProcess(
    db=app.db,
    config=app.config,
    queues=["default", "priority"],
    concurrency=4,
)

await worker.start()
```

## Retry Handling

```python
from surdantic.exceptions import JobRetryError

@worker("flaky_job", retry=3)
async def flaky_job(ctx):
    try:
        result = await unreliable_api_call()
    except ConnectionError:
        # Explicit retry with custom delay
        raise JobRetryError("API unavailable", retry_delay=300)
```

## Monitoring

```python
# Get pending job count
count = await queue.get_pending_count("default")

# Get job status
job = await queue.get_job("job:abc123")

# Cancel a pending job
await queue.cancel("job:abc123")

# Cleanup old completed jobs
deleted = await queue.cleanup(older_than_days=7)
```
