# Authorization

Surdantic's permission system lets you control who can access what with a flexible, composable API.

## Basic Permissions

Use decorators to define permission rules:

```python
from surdantic import Model, allow, roles, owner_only

class Post(Model):
    title: str
    content: str
    published: bool = False

@Post.read
def can_read_post(ctx):
    """Allow everyone to read."""
    return allow.all()

@Post.create_permission
def can_create_post(ctx):
    """Only authenticated users can create."""
    return allow.authenticated()

@Post.update
@Post.delete_permission
def can_modify_post(ctx):
    """Only owners or admins can modify."""
    return owner_only() | roles("admin")
```

## Permission Presets

### `allow` Presets

| Preset | Description |
|--------|-------------|
| `allow.all()` | Allow everyone (including anonymous) |
| `allow.none()` | Deny everyone |
| `allow.authenticated()` | Require authentication |
| `allow.verified()` | Require email verification |
| `allow.published()` | Allow access to published records only |

### Role-Based

```python
# Require any of these roles
roles("admin", "editor")

# Require ALL roles
roles("admin", "editor", require_all=True)
```

### Owner-Based

```python
# Only allow record owner
owner_only()
```

## Combining Permissions

Use logical operators to combine rules:

```python
# OR: Either condition
allow.published() | owner_only()

# AND: Both conditions
allow.authenticated() & roles("verified")

# NOT: Negate
~allow.authenticated()  # Deny authenticated users

# Complex combinations
(owner_only() | roles("admin")) & allow.verified()
```

## Permission Actions

| Decorator | HTTP Methods | Description |
|-----------|-------------|-------------|
| `@Model.read` | GET | Read single or list |
| `@Model.create_permission` | POST | Create new records |
| `@Model.update` | PUT, PATCH | Update records |
| `@Model.delete_permission` | DELETE | Delete records |
| `@Model.write` | POST, PUT, PATCH, DELETE | All write operations |

## Request Context

Permission functions receive a `RequestContext`:

```python
@Post.read
def can_read_post(ctx):
    # Check if user is authenticated
    if ctx.is_authenticated:
        return allow.all()
    
    # Access user data
    if ctx.user and ctx.user.is_superuser:
        return allow.all()
    
    # Check roles
    if ctx.has_role("admin"):
        return allow.all()
    
    # Only allow published posts for anonymous
    return allow.published()
```

## Record-Level Permissions

Permissions can check the specific record:

```python
from surdantic.auth.permissions import Permission, PermissionResult

class OnlyActiveUsers(Permission):
    def __call__(self, ctx, record=None):
        if record and hasattr(record, "is_active"):
            if not record.is_active:
                return PermissionResult(False, "User is not active")
        return PermissionResult(True)  

@User.read
def can_read_user(ctx):
    return OnlyActiveUsers()
```

## Field-Level Permissions

Control which fields users can see or modify:

```python
from surdantic import field_filter, exclude_fields

@User.output
@exclude_fields("password_hash", "email", roles_except=["admin", "self"])
def filter_user_output(user, ctx):
    """Hide sensitive fields except for admins or the user themselves."""
    return user

@Post.input("create")
@only_fields("title", "content", "tags")
def filter_post_input(data, ctx):
    """Only allow specific fields on creation."""
    return data
```

## Global Permissions

Set default permissions for all models:

```python
from surdantic.middleware import AuthMiddleware

# Require authentication for all write operations
@app.add_middleware(priority=80, actions=["create", "update", "delete"])
async def require_auth(request, call_next):
    if not hasattr(request.state, "user") or not request.state.user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)
    return await call_next(request)
```
