# Authentication

Surdantic provides a complete authentication system with JWT tokens, password hashing, and user management.

## Setup

Create a user model that inherits from `Auth`:

```python
from surdantic import Auth, Field

class User(Auth):
    email: str = Field(..., unique=True)
    username: str = Field(..., min_length=3)
    bio: str | None = None
    avatar_url: str | None = None

    class Config:
        auth = {
            "login_fields": ["email", "username"],
            "password_min_length": 8,
            "password_require_uppercase": False,
            "password_require_digit": True,
        }
```

Register the model:

```python
app = Surdantic(...)
app.register(User)
```

## Auto-Generated Endpoints

With `Auth`, you get these endpoints automatically:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/auth/register` | POST | Register a new user |
| `/auth/login` | POST | Login and get tokens |
| `/auth/logout` | POST | Logout (client-side) |
| `/auth/refresh` | POST | Refresh access token |
| `/auth/me` | GET | Get current user |
| `/auth/change-password` | POST | Change password |
| `/auth/password-reset-request` | POST | Request password reset |
| `/auth/password-reset` | POST | Reset password with token |
| `/auth/verify-email` | POST | Verify email with token |
| `/auth/resend-verification` | POST | Resend verification email |

## Registration

```bash
curl -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "username": "testuser",
    "password": "MyPassword123"
  }'
```

Response:

```json
{
  "user": {
    "id": "user:abc123",
    "email": "user@example.com",
    "username": "testuser",
    "roles": [],
    "email_verified": false
  },
  "access_token": "eyJ...",
  "refresh_token": "eyJ...",
  "token_type": "bearer"
}
```

## Login

```bash
curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "MyPassword123"}'
```

## Using Tokens

Include the access token in the `Authorization` header:

```bash
curl http://localhost:8000/posts \
  -H "Authorization: Bearer eyJ..."
```

## Token Refresh

Access tokens expire (default: 1 hour). Use the refresh token to get new tokens:

```bash
curl -X POST http://localhost:8000/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{"refresh_token": "eyJ..."}'
```

## Password Reset

### Request Reset

```bash
curl -X POST http://localhost:8000/auth/password-reset-request \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com"}'
```

### Complete Reset

```bash
curl -X POST http://localhost:8000/auth/password-reset \
  -H "Content-Type: application/json" \
  -d '{"token": "reset-token", "new_password": "NewPassword123"}'
```

## Programmatic Authentication

```python
# Register a user
user = await User.register(
    password="secret123",
    email="user@example.com",
    username="testuser",
)

# Authenticate
user = await User.authenticate(
    password="secret123",
    email="user@example.com",
)

# Check password
if user.verify_password("secret123"):
    print("Password matches!")

# Set new password
user.set_password("newpassword123")
await user.save()
```

## Roles

Manage user roles:

```python
# Add role
user.add_role("admin")
await user.save()

# Check roles
user.has_role("admin")  # True
user.has_any_role("admin", "moderator")  # True
user.has_all_roles("admin", "moderator")  # False

# Remove role
user.remove_role("admin")
await user.save()
```

## Configuration

Configure authentication in `SurdanticConfig`:

```python
from surdantic import SurdanticConfig

config = SurdanticConfig(
    jwt_secret="your-secret-key",
    jwt_expiry=3600,  # 1 hour
    jwt_refresh_expiry=604800,  # 7 days
    jwt_algorithm="HS256",
)
```
