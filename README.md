# Surdantic

[![PyPI version](https://badge.fury.io/py/surdantic.svg)](https://badge.fury.io/py/surdantic)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Tests](https://github.com/gokaykucuk/surdantic/workflows/Tests/badge.svg)](https://github.com/gokaykucuk/surdantic/actions)

**A Pydantic-first Python web framework for SurrealDB** — Auto-generate REST APIs, SSE subscriptions, authentication, and background workers from your Pydantic models.

Think of it as **Pocketbase, but in Python** with full extensibility.

## ✨ Features

- 🎯 **Pydantic-First**: Define models with Pydantic, get everything else for free
- 🚀 **Auto-Generated REST APIs**: Full CRUD endpoints with filtering, pagination, sorting
- 📡 **Real-time SSE**: Live query subscriptions with fine-grained filtering
- 🔐 **Built-in Auth**: JWT authentication with roles, permissions, OAuth support
- 🛡️ **Flexible Authorization**: Presets (`allow.authenticated()`, `owner_only()`, `roles("admin")`) and custom rules
- 📝 **History Tracking**: Full audit trail with version restoration
- ⚡ **Background Workers**: SurrealDB-based distributed job queue
- 🔌 **Middleware System**: Request/response processing with model/action scoping

## 🚀 Quickstart

### Installation

```bash
pip install surdantic
```

### Create Your First App

```python
from surdantic import Surdantic, Model, Auth
from pydantic import EmailStr

app = Surdantic(
    surreal_url="ws://localhost:8000/rpc",
    surreal_namespace="myapp",
    surreal_database="main",
)

# Define your models
class User(Model, Auth):
    email: EmailStr
    username: str
    bio: str = ""

class Post(Model):
    title: str
    content: str
    published: bool = False
    
    class Config:
        track_history = True  # Enable audit trail

# Register and run
app.register(User, Post)

if __name__ == "__main__":
    app.run()
```

**That's it!** You now have:

| Endpoint | Description |
|----------|-------------|
| `POST /users` | Create user |
| `GET /users` | List users (paginated) |
| `GET /users/:id` | Get user |
| `PATCH /users/:id` | Update user |
| `DELETE /users/:id` | Delete user |
| `GET /users/sse` | Real-time updates |
| `POST /auth/register` | Register |
| `POST /auth/login` | Login |
| `POST /auth/refresh` | Refresh token |
| ... and more for posts |

## 📖 Documentation

- [Full Documentation](https://surdantic.readthedocs.io)
- [API Reference](https://surdantic.readthedocs.io/api)
- [Examples](./examples)

## 🔐 Authorization

```python
from surdantic import allow, roles, owner_only

@Post.read
def can_read(ctx):
    return allow.published() | owner_only()

@Post.write  
def can_write(ctx):
    return owner_only() | roles("admin", "editor")
```

## 📡 Real-time SSE

```python
@Post.sse_filter
async def filter_updates(post, event, ctx):
    if not post.published and post.owner != ctx.user.id:
        return None  # Don't send
    return post
```

## ⚡ Background Workers

```python
from surdantic import worker

@worker("send_notification", retry=3, timeout=300)
async def send_notification(ctx, user_id: str, message: str):
    user = await User.get(user_id)
    await send_email(user.email, message)

# Enqueue from anywhere
await queue.enqueue("send_notification", user_id="user:123", message="Hello!")
```

## 🛠️ CLI

```bash
surdantic run          # Run the server
surdantic worker       # Run background workers  
surdantic db init      # Initialize database
surdantic db migrate   # Run migrations
surdantic routes       # Show all routes
```

## 📦 Requirements

- Python 3.12+
- SurrealDB 1.0+

## 🤝 Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## 📄 License

MIT License - see [LICENSE](LICENSE) for details.
