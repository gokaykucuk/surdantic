"""Auth mixin for models that support authentication."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar

import bcrypt as _bcrypt
from pydantic import Field

from surdantic.model.base import Model, _model_registry


def _hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return _bcrypt.hashpw(password.encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, hashed: str) -> bool:
    """Verify a password against a hash."""
    return _bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


class AuthConfig:
    """Configuration for authentication."""

    def __init__(
        self,
        login_fields: list[str] | None = None,
        password_min_length: int = 8,
        password_require_uppercase: bool = False,
        password_require_lowercase: bool = False,
        password_require_digit: bool = False,
        password_require_special: bool = False,
        jwt_expiry: int | None = None,
        refresh_expiry: int | None = None,
        require_email_verification: bool = False,
        enable_2fa: bool = False,
        oauth_providers: list[str] | None = None,
    ):
        self.login_fields = login_fields or ["email"]
        self.password_min_length = password_min_length
        self.password_require_uppercase = password_require_uppercase
        self.password_require_lowercase = password_require_lowercase
        self.password_require_digit = password_require_digit
        self.password_require_special = password_require_special
        self.jwt_expiry = jwt_expiry
        self.refresh_expiry = refresh_expiry
        self.require_email_verification = require_email_verification
        self.enable_2fa = enable_2fa
        self.oauth_providers = oauth_providers or []


class Auth(Model):
    """Mixin for models that support authentication.

    Add this as a mixin to your User model:

        class User(Model, Auth):
            email: EmailStr
            username: str

    This provides:
    - Password hashing and verification
    - Login/logout functionality
    - Email verification
    - Role management
    """

    # Authentication fields
    password_hash: str | None = Field(
        default=None,
        exclude=True,
        description="Hashed password (never exposed in API)",
    )
    email_verified: bool = Field(
        default=False,
        description="Whether email has been verified",
    )
    email_verification_token: str | None = Field(
        default=None,
        exclude=True,
    )
    password_reset_token: str | None = Field(
        default=None,
        exclude=True,
    )
    password_reset_expires: datetime | None = Field(
        default=None,
        exclude=True,
    )
    last_login: datetime | None = Field(
        default=None,
        description="Last login timestamp",
    )
    roles: list[str] = Field(
        default_factory=list,
        description="User roles",
    )
    is_active: bool = Field(
        default=True,
        description="Whether user account is active",
    )
    is_superuser: bool = Field(
        default=False,
        description="Whether user is a superuser",
    )

    # Class-level auth configuration
    _auth_config: ClassVar[AuthConfig] = AuthConfig()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Initialize auth subclass."""
        super().__init_subclass__(**kwargs)

        # Parse auth config from Config class
        if hasattr(cls, "Config") and hasattr(cls.Config, "auth"):
            auth_config = cls.Config.auth
            if isinstance(auth_config, dict):
                cls._auth_config = AuthConfig(**auth_config)
            elif isinstance(auth_config, AuthConfig):
                cls._auth_config = auth_config

    def set_password(self, password: str) -> None:
        """Set the user's password.

        Args:
            password: Plain text password to hash

        Raises:
            ValueError: If password doesn't meet requirements
        """
        self._validate_password(password)
        self.password_hash = _hash_password(password)

    def verify_password(self, password: str) -> bool:
        """Verify a password against the stored hash.

        Args:
            password: Plain text password to verify

        Returns:
            True if password matches
        """
        if not self.password_hash:
            return False
        return _verify_password(password, self.password_hash)

    def _validate_password(self, password: str) -> None:
        """Validate password against requirements.

        Args:
            password: Password to validate

        Raises:
            ValueError: If password doesn't meet requirements
        """
        config = self.__class__._auth_config
        errors = []

        if len(password) < config.password_min_length:
            errors.append(f"Password must be at least {config.password_min_length} characters")

        if config.password_require_uppercase and not any(c.isupper() for c in password):
            errors.append("Password must contain at least one uppercase letter")

        if config.password_require_lowercase and not any(c.islower() for c in password):
            errors.append("Password must contain at least one lowercase letter")

        if config.password_require_digit and not any(c.isdigit() for c in password):
            errors.append("Password must contain at least one digit")

        if config.password_require_special:
            special_chars = "!@#$%^&*()_+-=[]{}|;:',.<>?/`~"
            if not any(c in special_chars for c in password):
                errors.append("Password must contain at least one special character")

        if errors:
            from surdantic.exceptions import ValidationError

            raise ValidationError("Password validation failed", errors=[{"field": "password", "messages": errors}])

    def has_role(self, role: str) -> bool:
        """Check if user has a specific role.

        Args:
            role: Role name to check

        Returns:
            True if user has the role
        """
        return role in (self.roles or [])

    def has_any_role(self, *roles: str) -> bool:
        """Check if user has any of the specified roles.

        Args:
            *roles: Role names to check

        Returns:
            True if user has any of the roles
        """
        user_roles = set(self.roles or [])
        return bool(user_roles & set(roles))

    def has_all_roles(self, *roles: str) -> bool:
        """Check if user has all of the specified roles.

        Args:
            *roles: Role names to check

        Returns:
            True if user has all roles
        """
        user_roles = set(self.roles or [])
        return set(roles).issubset(user_roles)

    def add_role(self, role: str) -> None:
        """Add a role to the user.

        Args:
            role: Role name to add
        """
        if self.roles is None:
            self.roles = []
        if role not in self.roles:
            self.roles.append(role)

    def remove_role(self, role: str) -> None:
        """Remove a role from the user.

        Args:
            role: Role name to remove
        """
        if self.roles and role in self.roles:
            self.roles.remove(role)

    @classmethod
    async def authenticate(cls, password: str, **credentials: Any) -> "Auth | None":
        """Authenticate a user with credentials.

        Args:
            password: Plain text password
            **credentials: Login field values (e.g., email="user@example.com")

        Returns:
            User instance if authentication successful, None otherwise
        """
        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        # Build query to find user
        table = cls._get_table_name()
        conditions = []
        params: dict[str, Any] = {}

        for field, value in credentials.items():
            conditions.append(f"{field} = ${field}")
            params[field] = value

        if not conditions:
            return None

        sql = f"SELECT * FROM {table} WHERE {' AND '.join(conditions)} LIMIT 1"
        results = await db.query(sql, params)

        if not results or not isinstance(results[0], dict):
            return None

        user = cls._from_db(results[0])

        # Verify password
        if not user.verify_password(password):
            return None

        # Check if account is active
        if not user.is_active:
            return None

        # Update last login
        user.last_login = datetime.now()
        await user.save()

        return user

    @classmethod
    async def register(
        cls,
        password: str,
        **data: Any,
    ) -> "Auth":
        """Register a new user.

        Args:
            password: Plain text password
            **data: User data

        Returns:
            Created user instance
        """
        # Create instance to validate
        user = cls(**data)
        user.set_password(password)

        # Check for unique fields
        config = cls._auth_config
        for field in config.login_fields:
            if field in data:
                existing = await cls.find_one(**{field: data[field]})
                if existing:
                    from surdantic.exceptions import ConflictError

                    raise ConflictError(f"{field} already exists", field=field)

        # Save user
        await user.save()
        return user

    def generate_email_verification_token(self) -> str:
        """Generate an email verification token.

        Returns:
            Verification token
        """
        import secrets

        token = secrets.token_urlsafe(32)
        self.email_verification_token = token
        return token

    async def verify_email(self, token: str) -> bool:
        """Verify email with token.

        Args:
            token: Verification token

        Returns:
            True if verification successful
        """
        if self.email_verification_token == token:
            self.email_verified = True
            self.email_verification_token = None
            await self.save()
            return True
        return False

    def generate_password_reset_token(self, expires_in: int = 3600) -> str:
        """Generate a password reset token.

        Args:
            expires_in: Token expiry in seconds (default 1 hour)

        Returns:
            Reset token
        """
        import secrets
        from datetime import timedelta

        token = secrets.token_urlsafe(32)
        self.password_reset_token = token
        self.password_reset_expires = datetime.now() + timedelta(seconds=expires_in)
        return token

    async def reset_password(self, token: str, new_password: str) -> bool:
        """Reset password with token.

        Args:
            token: Reset token
            new_password: New password to set

        Returns:
            True if reset successful
        """
        if self.password_reset_token != token:
            return False

        if self.password_reset_expires and datetime.now() > self.password_reset_expires:
            return False

        self.set_password(new_password)
        self.password_reset_token = None
        self.password_reset_expires = None
        await self.save()
        return True
