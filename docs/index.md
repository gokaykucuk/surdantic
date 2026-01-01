# Surdantic

<p align="center">
  <strong>A Pydantic-first Python framework for SurrealDB</strong>
</p>

<p align="center">
  Auto-generate REST APIs, SSE subscriptions, authentication, and background workers from your Pydantic models.
</p>

---

## Features

- 🚀 **Zero Boilerplate** - Define models, get full REST APIs automatically
- 🔐 **Built-in Auth** - JWT authentication, roles, permissions out of the box
- 📡 **Real-time** - SSE subscriptions powered by SurrealDB LIVE queries
- ⚡ **Background Workers** - Distributed task processing with retry and scheduling
- 📜 **History Tracking** - Automatic versioning and audit trails
- 🔧 **Fully Extensible** - Override any default behavior

## Quick Example

```python
from surdantic import Surdantic, Model, Auth, allow, owner_only

app = Surdantic(
    surreal_url="ws://localhost:8000/rpc",
    surreal_namespace="myapp",
    surreal_database="main",
)

class User(Auth):
    email: str
    username: str

class Post(Model):
    title: str
    content: str
    published: bool = False

@Post.read
def can_read_post(ctx):
    return allow.published() | owner_only()

app.register(User, Post)

if __name__ == "__main__":
    app.run()
```

This gives you:

- `POST /posts` - Create a post
- `GET /posts` - List posts (paginated, filtered)
- `GET /posts/{id}` - Get a single post
- `PATCH /posts/{id}` - Update a post
- `DELETE /posts/{id}` - Delete a post
- `GET /posts/sse` - Subscribe to post updates
- `POST /auth/register` - Register a user
- `POST /auth/login` - Login
- And more...

## Installation

```bash
pip install surdantic
```

## Requirements

- Python 3.12+
- SurrealDB 1.0+

## Next Steps

- [Installation Guide](getting-started/installation.md)
- [Quick Start Tutorial](getting-started/quickstart.md)
- [API Reference](api/surdantic.md)
