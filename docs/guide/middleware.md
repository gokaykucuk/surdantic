# Middleware

Surdantic uses a middleware system for request/response processing.

## Adding Middleware

### Decorator Approach

```python
@app.add_middleware(priority=50)
async def my_middleware(request, call_next):
    # Before request
    print(f"Request: {request.method} {request.url.path}")
    
    response = await call_next(request)
    
    # After response
    print(f"Response: {response.status_code}")
    
    return response
```

### With Options

```python
@app.add_middleware(
    priority=100,              # Higher = runs first
    models=[Post, Comment],    # Only for these models
    actions=["create", "update"],  # Only for these actions
)
async def validate_content(request, call_next):
    """Validate content for posts and comments."""
    ...
```

## Priority

Middleware runs in priority order (highest first):

| Priority | Description |
|----------|-------------|
| 100-90 | Error handling, logging |
| 89-70 | Auth, CORS |
| 69-50 | Business logic |
| 49-0 | Cleanup |

## Built-in Middleware

Surdantic includes several built-in middleware classes:

### TimingMiddleware

Adds timing headers to responses.

```python
from surdantic.middleware import TimingMiddleware

app.middleware.add(TimingMiddleware())
```

### ErrorHandlerMiddleware

Converts exceptions to JSON responses.

```python
from surdantic.middleware import ErrorHandlerMiddleware

app.middleware.add(ErrorHandlerMiddleware())
```

### CORSMiddleware

Handles Cross-Origin Resource Sharing.

```python
from surdantic.middleware import CORSMiddleware

app.middleware.add(CORSMiddleware(
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
))
```

### AuthMiddleware

Extracts and validates JWT tokens.

```python
from surdantic.middleware import AuthMiddleware

app.middleware.add(AuthMiddleware(
    jwt_manager=app.jwt_manager,
    user_model=User,
))
```

### RequestLoggingMiddleware

Logs all requests.

```python
from surdantic.middleware import RequestLoggingMiddleware

app.middleware.add(RequestLoggingMiddleware(
    log_body=True,
    log_headers=["Authorization", "Content-Type"],
))
```

### RateLimitMiddleware

Rate limits requests by IP or user.

```python
from surdantic.middleware import RateLimitMiddleware

app.middleware.add(RateLimitMiddleware(
    max_requests=100,
    window_seconds=60,
    by_user=True,  # Rate limit per user instead of IP
))
```

## Custom Middleware Class

```python
from surdantic.middleware import Middleware

class MyMiddleware(Middleware):
    """Custom middleware class."""
    
    priority = 75
    models = None  # All models
    actions = None  # All actions
    
    async def __call__(self, request, call_next):
        # Your logic here
        return await call_next(request)
```

## Model-Specific Middleware

```python
@app.add_middleware(models=[Post])
async def post_middleware(request, call_next):
    """Only runs for Post endpoints."""
    request.state.is_post_request = True
    return await call_next(request)
```

## Action-Specific Middleware

```python
@app.add_middleware(actions=["delete"])
async def delete_confirmation(request, call_next):
    """Require confirmation for deletes."""
    if not request.headers.get("X-Confirm-Delete"):
        return JSONResponse(
            {"error": "X-Confirm-Delete header required"},
            status_code=400,
        )
    return await call_next(request)
```

## Request State

Pass data between middleware:

```python
@app.add_middleware(priority=100)
async def set_request_id(request, call_next):
    import uuid
    request.state.request_id = str(uuid.uuid4())
    return await call_next(request)

@app.add_middleware(priority=50)
async def log_request(request, call_next):
    request_id = getattr(request.state, "request_id", "unknown")
    print(f"[{request_id}] Processing request...")
    return await call_next(request)
```
