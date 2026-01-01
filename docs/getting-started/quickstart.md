# Quick Start

This guide will walk you through building a simple blog API with Surdantic.

## 1. Create Your App

```python
# main.py
from surdantic import Surdantic

app = Surdantic(
    surreal_url="ws://localhost:8000/rpc",
    surreal_namespace="blog",
    surreal_database="main",
    debug=True,
)
```

## 2. Define Models

```python
from surdantic import Model, Auth, Field

class User(Auth):
    """User model with authentication."""
    email: str
    username: str = Field(..., min_length=3)
    bio: str | None = None

class Post(Model):
    """Blog post model."""
    title: str = Field(..., min_length=1, max_length=200)
    content: str
    published: bool = False

    class Config:
        track_history = True  # Enable version tracking
```

## 3. Add Authorization

```python
from surdantic import allow, owner_only, roles

@Post.read
def can_read_post(ctx):
    """Anyone can read published posts, owners can read their own."""
    return allow.published() | owner_only()

@Post.write
def can_write_post(ctx):
    """Only authenticated users can create/update."""
    return allow.authenticated()

@Post.delete_permission
def can_delete_post(ctx):
    """Only owners or admins can delete."""
    return owner_only() | roles("admin")
```

## 4. Register and Run

```python
app.register(User, Post)

if __name__ == "__main__":
    app.run()
```

## 5. Test Your API

### Register a User

```bash
curl -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "username": "testuser", "password": "secret123"}'
```

### Login

```bash
curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "secret123"}'
```

### Create a Post

```bash
curl -X POST http://localhost:8000/posts \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -d '{"title": "Hello World", "content": "My first post!"}'
```

### List Posts

```bash
curl http://localhost:8000/posts?page=1&per_page=10&sort=-created_at
```

### Subscribe to Updates (SSE)

```bash
curl http://localhost:8000/posts/sse
```

## Full Example

See [examples/blog_app.py](https://github.com/your-username/surdantic/blob/main/examples/blog_app.py) for a complete example with all features.

## Next Steps

- [Models Guide](../guide/models.md) - Learn about model configuration
- [Authentication](../guide/authentication.md) - Set up auth flows
- [API Reference](../api/surdantic.md) - Full API documentation
