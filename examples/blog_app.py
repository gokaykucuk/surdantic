"""Example Surdantic application demonstrating all features."""

from datetime import datetime
from typing import Optional

from pydantic import EmailStr, Field

from surdantic import (
    Surdantic,
    Model,
    Auth,
    allow,
    roles,
    owner_only,
    worker,
    field_filter,
    only_fields,
)

# ─────────────────────────────────────────────────────────────────
# APPLICATION SETUP
# ─────────────────────────────────────────────────────────────────

app = Surdantic(
    surreal_url="ws://localhost:8000/rpc",
    surreal_namespace="blog",
    surreal_database="main",
    debug=True,
)

# ─────────────────────────────────────────────────────────────────
# MODELS
# ─────────────────────────────────────────────────────────────────


class User(Model, Auth):
    """User model with authentication."""

    email: EmailStr
    username: str = Field(..., min_length=3, max_length=50)
    bio: Optional[str] = None
    avatar_url: Optional[str] = None

    class Config:
        auth = {
            "login_fields": ["email", "username"],
            "password_min_length": 8,
        }


class Category(Model):
    """Blog category."""

    name: str
    slug: str = Field(..., unique=True)
    description: Optional[str] = None


class Post(Model):
    """Blog post with history tracking."""

    title: str = Field(..., min_length=1, max_length=200)
    slug: str = Field(..., unique=True)
    content: str
    excerpt: Optional[str] = None
    published: bool = False
    published_at: Optional[datetime] = None
    category: Optional[str] = None  # Reference to Category ID
    tags: list[str] = []
    view_count: int = 0

    class Config:
        track_history = True
        relations = {
            "category": "Category",
            "author": "User",
        }


class Comment(Model):
    """Comments on blog posts."""

    content: str = Field(..., min_length=1, max_length=5000)
    post: str  # Reference to Post ID

    class Config:
        relations = {
            "post": "Post",
            "author": "User",
        }


# ─────────────────────────────────────────────────────────────────
# AUTHORIZATION RULES
# ─────────────────────────────────────────────────────────────────


# Users: Anyone can read public info
@User.output
@field_filter(
    exclude=["password_hash", "email"],
    roles_except=["admin", "self"],
)
def filter_user_output(user: User, ctx):
    """Filter sensitive user data."""
    return user


# Categories: Public read, admin write
@Category.read
def can_read_category(ctx):
    return allow.all()


@Category.write
def can_write_category(ctx):
    return roles("admin")


# Posts: Public read for published, owner/admin write
@Post.read
def can_read_post(ctx):
    return allow.published() | owner_only() | roles("admin")


@Post.create_permission
def can_create_post(ctx):
    return allow.authenticated()


@Post.update
@Post.delete_permission
def can_modify_post(ctx):
    return owner_only() | roles("admin", "editor")


# Comments: Authenticated create, owner modify
@Comment.read
def can_read_comment(ctx):
    return allow.all()


@Comment.create_permission
def can_create_comment(ctx):
    return allow.authenticated()


@Comment.update
@Comment.delete_permission
def can_modify_comment(ctx):
    return owner_only() | roles("admin")


# ─────────────────────────────────────────────────────────────────
# INPUT/OUTPUT FILTERING
# ─────────────────────────────────────────────────────────────────


@Post.input("create")
@only_fields("title", "slug", "content", "excerpt", "category", "tags")
def filter_post_create_input(data: dict, ctx):
    """Only allow specific fields on post creation."""
    return data


@Post.input("update")
@only_fields("title", "content", "excerpt", "published", "category", "tags")
def filter_post_update_input(data: dict, ctx):
    """Filter fields on update and handle publishing logic."""
    # Only allow publishing if user has permission
    if data.get("published") and not ctx.has_any_role("admin", "editor"):
        if not ctx.is_owner(data):
            data.pop("published", None)
    return data


# ─────────────────────────────────────────────────────────────────
# LIFECYCLE HOOKS
# ─────────────────────────────────────────────────────────────────


@Post.before_create
async def generate_post_slug(data: dict):
    """Generate slug from title if not provided."""
    if "slug" not in data and "title" in data:
        # Simple slugify
        slug = data["title"].lower()
        slug = "".join(c if c.isalnum() or c == " " else "" for c in slug)
        data["slug"] = slug.replace(" ", "-")
    return data


@Post.on_create
async def on_post_created(post: Post, ctx=None):
    """Called after a post is created."""
    # Queue notification job
    if ctx and ctx.queue:
        await ctx.queue.enqueue("notify_new_post", post_id=str(post.id))


@Post.on_update
async def on_post_updated(post: Post, changes: dict, ctx=None):
    """Called after a post is updated."""
    # Handle publishing
    if changes.get("published") is True:
        post.published_at = datetime.now()
        await post.save()

        # Notify subscribers
        if ctx and ctx.queue:
            await ctx.queue.enqueue("notify_post_published", post_id=str(post.id))


# ─────────────────────────────────────────────────────────────────
# SSE FILTERING
# ─────────────────────────────────────────────────────────────────


@Post.sse_filter
async def filter_post_sse(post: Post, event: str, ctx):
    """Filter SSE events for posts."""
    # Non-owners only see published posts
    if ctx.user is None or ctx.user.id != post.owner:
        if not post.published:
            return None
    return post


# ─────────────────────────────────────────────────────────────────
# BACKGROUND WORKERS
# ─────────────────────────────────────────────────────────────────


@worker("notify_new_post", retry=3)
async def notify_new_post(ctx, post_id: str):
    """Notify admins about a new post."""
    post = await Post.get(post_id)
    if post:
        ctx.log.info(f"New post created: {post.title}")
        # In production: send email, push notification, etc.


@worker("notify_post_published", retry=3)
async def notify_post_published(ctx, post_id: str):
    """Notify subscribers about a published post."""
    post = await Post.get(post_id)
    if post:
        ctx.log.info(f"Post published: {post.title}")
        # In production: notify all subscribers


@worker("cleanup_old_views", queue="maintenance")
async def cleanup_old_views(ctx):
    """Periodic cleanup task."""
    ctx.log.info("Running cleanup task")
    # Clean up old data, vacuum database, etc.


# ─────────────────────────────────────────────────────────────────
# MIDDLEWARE
# ─────────────────────────────────────────────────────────────────


@app.add_middleware(priority=100)
async def log_requests(request, call_next):
    """Log all incoming requests."""
    import time

    start = time.time()
    response = await call_next(request)
    duration = time.time() - start

    user_id = "anonymous"
    if hasattr(request, "state") and hasattr(request.state, "user") and request.state.user:
        user_id = request.state.user.id

    print(f"[{user_id}] {request.method} {request.url.path} -> {response.status_code} ({duration:.3f}s)")

    return response


# ─────────────────────────────────────────────────────────────────
# CUSTOM ROUTES
# ─────────────────────────────────────────────────────────────────


@app.route("/health", methods=["GET"])
async def health_check(request):
    """Health check endpoint."""
    from starlette.responses import JSONResponse

    return JSONResponse({"status": "healthy"})


@app.route("/stats", methods=["GET"])
async def get_stats(request):
    """Get blog statistics."""
    from starlette.responses import JSONResponse

    post_count = await Post.count(published=True)
    user_count = await User.count()
    comment_count = await Comment.count()

    return JSONResponse({
        "posts": post_count,
        "users": user_count,
        "comments": comment_count,
    })


# ─────────────────────────────────────────────────────────────────
# CUSTOM SSE CHANNEL
# ─────────────────────────────────────────────────────────────────


@app.sse_channel("/notifications")
async def notification_stream(ctx):
    """Custom SSE channel for user notifications."""
    import asyncio

    if ctx.user is None:
        yield {"event": "error", "data": '{"message": "Unauthorized"}'}
        return

    # Simulate notifications
    while True:
        await asyncio.sleep(30)
        yield {
            "event": "notification",
            "data": '{"message": "You have new activity"}',
        }


# ─────────────────────────────────────────────────────────────────
# REGISTER MODELS AND RUN
# ─────────────────────────────────────────────────────────────────

app.register(User, Category, Post, Comment)

if __name__ == "__main__":
    app.run()
