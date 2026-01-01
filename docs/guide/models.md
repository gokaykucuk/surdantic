# Models

Models are the core of Surdantic. Define your data schema using Pydantic, and Surdantic handles the rest.

## Basic Model

```python
from surdantic import Model, Field

class Post(Model):
    title: str
    content: str
    published: bool = False
    tags: list[str] = []
```

Every model automatically includes:

- `id` - Unique identifier (SurrealDB record ID)
- `created_at` - Creation timestamp
- `updated_at` - Last update timestamp
- `owner` - ID of the user who created the record

## Model Configuration

Use the inner `Config` class to customize behavior:

```python
class Post(Model):
    title: str
    content: str

    class Config:
        # Custom table name (default: lowercase class name)
        table_name = "blog_posts"
        
        # Custom URL prefix (default: /{table_name}s)
        url_prefix = "/posts"
        
        # Enable history tracking
        track_history = True
        
        # Enable soft delete
        soft_delete = True
        
        # Define relations
        relations = {
            "author": "User",
            "category": "Category",
        }
        
        # Disable specific endpoints
        disabled_endpoints = ["delete"]
        
        # Define indexes
        indexes = [
            {"fields": ["title"], "unique": True},
            {"fields": ["created_at"]},
        ]
```

## Custom Fields

Use `Field` for additional metadata:

```python
from surdantic import Field

class User(Model):
    email: str = Field(..., unique=True)
    username: str = Field(..., min_length=3, max_length=50)
    password_hash: str = Field(..., hidden=True)  # Excluded from API
    role: str = Field(default="user", readonly=True)  # Can't change after creation
```

## Relations

Define relationships between models:

```python
from surdantic import Relation

class Post(Model):
    title: str
    author: str  # Reference to User ID
    category: str | None = None  # Optional reference

    class Config:
        relations = {
            "author": "User",
            "category": "Category",
        }

# Include relations in queries
posts = await Post.query().include("author", "category").all()
```

## CRUD Operations

### Create

```python
post = await Post.create(
    title="Hello World",
    content="My first post",
    owner=user.id,
)
```

### Read

```python
# Get by ID
post = await Post.get("post:abc123")

# Get or 404
post = await Post.get_or_404("post:abc123")

# Find by criteria
posts = await Post.find(published=True)

# Find one
post = await Post.find_one(title="Hello World")
```

### Update

```python
post.title = "Updated Title"
await post.save()

# Or update by ID
await Post.update_by_id("post:abc123", {"title": "New Title"})
```

### Delete

```python
await post.delete()

# Or delete by ID
await Post.delete_by_id("post:abc123")
```

## Query Builder

Build complex queries with a fluent interface:

```python
results = await Post.query()\
    .filter(published=True)\
    .filter(tags__contains="python")\
    .order_by("-created_at")\
    .limit(10)\
    .include("author")\
    .all()

# Pagination
page = await Post.query()\
    .filter(published=True)\
    .paginate(page=1, per_page=20)

# Count
count = await Post.count(published=True)

# Exists
exists = await Post.exists(title="Hello World")
```

## Lifecycle Hooks

Run code before or after CRUD operations:

```python
@Post.before_create
async def set_slug(data: dict):
    """Generate slug before creation."""
    data["slug"] = data["title"].lower().replace(" ", "-")
    return data

@Post.on_create
async def notify_subscribers(post: Post, ctx=None):
    """Called after creation."""
    if ctx and ctx.queue:
        await ctx.queue.enqueue("notify_new_post", post_id=post.id)

@Post.on_update
async def log_changes(post: Post, changes: dict, ctx=None):
    """Called after update with changed fields."""
    print(f"Post {post.id} updated: {changes}")
```
