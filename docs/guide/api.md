# API Endpoints

Surdantic auto-generates RESTful API endpoints for each registered model.

## Generated Endpoints

For a model `Post`, you get:

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/posts` | Create a post |
| GET | `/posts` | List posts |
| GET | `/posts/{id}` | Get a specific post |
| PATCH | `/posts/{id}` | Partial update |
| PUT | `/posts/{id}` | Full replace |
| DELETE | `/posts/{id}` | Delete a post |
| GET | `/posts/sse` | SSE subscription |

## Query Parameters

### Pagination

```bash
GET /posts?page=1&per_page=20
```

Response includes pagination metadata:

```json
{
  "items": [...],
  "total": 100,
  "page": 1,
  "per_page": 20,
  "pages": 5,
  "has_next": true,
  "has_prev": false
}
```

### Sorting

```bash
# Ascending
GET /posts?sort=created_at

# Descending (prefix with -)
GET /posts?sort=-created_at

# Multiple fields
GET /posts?sort=-created_at,title
```

### Filtering

```bash
# Exact match
GET /posts?filter[published]=true

# Comparison operators
GET /posts?filter[view_count][gte]=100
GET /posts?filter[created_at][lt]=2024-01-01
```

Supported operators:
- `eq` - Equal (default)
- `ne` - Not equal
- `gt` - Greater than
- `gte` - Greater than or equal
- `lt` - Less than
- `lte` - Less than or equal
- `like` - LIKE pattern
- `in` - In list

### Field Selection

```bash
GET /posts?fields=id,title,created_at
```

### Relation Inclusion

```bash
GET /posts?include=author,category
```

## Custom Endpoints

Add custom endpoints to models:

```python
@Post.endpoint("/posts/{id}/publish", methods=["POST"])
async def publish_post(ctx, id: str):
    """Custom endpoint to publish a post."""
    post = await Post.get_or_404(id)
    
    # Check permission
    if not ctx.is_owner(post) and not ctx.has_role("admin"):
        raise PermissionDeniedError("Only owner or admin can publish")
    
    post.published = True
    post.published_at = datetime.now()
    await post.save()
    
    return post

@Post.endpoint("/posts/featured", methods=["GET"])
async def featured_posts(ctx):
    """Get featured posts."""
    return await Post.find(featured=True, published=True, limit=5)
```

## Custom Routes

Add routes not tied to a model:

```python
from starlette.responses import JSONResponse

@app.route("/health", methods=["GET"])
async def health_check(request):
    return JSONResponse({"status": "healthy"})

@app.route("/stats", methods=["GET"])
async def get_stats(request):
    return JSONResponse({
        "posts": await Post.count(),
        "users": await User.count(),
    })
```

## Error Responses

All errors return consistent JSON:

```json
{
  "error": "NOT_FOUND",
  "message": "Post not found",
  "details": {
    "resource_type": "Post",
    "resource_id": "post:abc123"
  }
}
```

HTTP status codes:
- `400` - Validation error
- `401` - Unauthorized
- `403` - Permission denied
- `404` - Not found
- `409` - Conflict
- `429` - Too many requests
- `500` - Internal error

## Disabling Endpoints

Disable specific endpoints per model:

```python
class Post(Model):
    title: str
    
    class Config:
        disabled_endpoints = ["delete", "replace"]
```
