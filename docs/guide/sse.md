# SSE Subscriptions

Surdantic provides real-time updates via Server-Sent Events (SSE), powered by SurrealDB's LIVE query feature.

## Auto-Generated SSE Endpoint

Every model gets an SSE endpoint at `/{model_plural}/sse`:

```bash
curl http://localhost:8000/posts/sse
```

This streams events whenever records are created, updated, or deleted:

```
event: connected
data: {"message": "Connected to post stream"}

event: create
data: {"id": "post:abc123", "title": "New Post", ...}

event: update
data: {"id": "post:abc123", "title": "Updated Title", ...}

event: delete
data: {"id": "post:abc123"}

event: heartbeat
data: ping
```

## Filtering Events

### Query Parameter Filters

```bash
# Only published posts
curl "http://localhost:8000/posts/sse?filter[published]=true"

# Only posts by specific author
curl "http://localhost:8000/posts/sse?filter[author]=user:123"
```

### SSE Filter Decorator

```python
@Post.sse_filter
async def filter_post_sse(post: Post, event: str, ctx):
    """Filter SSE events."""
    # Hide unpublished posts from non-owners
    if ctx.user is None or ctx.user.id != post.owner:
        if not post.published:
            return None  # Skip this event
    
    return post
```

## Authentication

For authenticated SSE streams, pass the token as a query parameter:

```bash
curl "http://localhost:8000/posts/sse?token=YOUR_JWT_TOKEN"
```

## Custom SSE Channels

Create SSE channels not tied to a model:

```python
@app.sse_channel("/notifications")
async def notification_stream(ctx):
    """Custom SSE channel for user notifications."""
    if ctx.user is None:
        yield {"event": "error", "data": '{"message": "Unauthorized"}'}
        return
    
    import asyncio
    
    while True:
        # Check for notifications
        notifications = await get_user_notifications(ctx.user.id)
        
        for notification in notifications:
            yield {
                "event": "notification",
                "data": json.dumps(notification),
            }
        
        await asyncio.sleep(5)
```

## JavaScript Client

```javascript
const eventSource = new EventSource('http://localhost:8000/posts/sse');

eventSource.addEventListener('create', (event) => {
    const post = JSON.parse(event.data);
    console.log('New post:', post);
});

eventSource.addEventListener('update', (event) => {
    const post = JSON.parse(event.data);
    console.log('Updated post:', post);
});

eventSource.addEventListener('delete', (event) => {
    const data = JSON.parse(event.data);
    console.log('Deleted post:', data.id);
});

eventSource.onerror = (error) => {
    console.error('SSE error:', error);
    eventSource.close();
};
```

## Disabling SSE

Disable SSE for a model:

```python
class Post(Model):
    title: str
    
    class Config:
        disabled_endpoints = ["subscribe"]
```
