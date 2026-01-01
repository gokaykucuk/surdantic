"""Permission presets for Surdantic authorization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from surdantic.api.context import RequestContext


@dataclass
class PermissionResult:
    """Result of a permission check."""

    allowed: bool
    reason: str | None = None

    def __bool__(self) -> bool:
        return self.allowed

    def __or__(self, other: "PermissionResult | Permission") -> "PermissionResult":
        """Combine with OR logic."""
        if isinstance(other, Permission):
            # Can't evaluate permission without context here
            return PermissionResult(self.allowed, self.reason)
        return PermissionResult(self.allowed or other.allowed)

    def __and__(self, other: "PermissionResult | Permission") -> "PermissionResult":
        """Combine with AND logic."""
        if isinstance(other, Permission):
            return PermissionResult(self.allowed, self.reason)
        return PermissionResult(self.allowed and other.allowed)

    def __invert__(self) -> "PermissionResult":
        """Negate the result."""
        return PermissionResult(not self.allowed, self.reason)


class Permission:
    """Base class for permission checks."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        """Evaluate the permission.

        Args:
            ctx: The request context
            record: Optional record being accessed

        Returns:
            PermissionResult
        """
        raise NotImplementedError

    def __or__(self, other: "Permission") -> "OrPermission":
        """Combine with OR logic."""
        return OrPermission(self, other)

    def __and__(self, other: "Permission") -> "AndPermission":
        """Combine with AND logic."""
        return AndPermission(self, other)

    def __invert__(self) -> "NotPermission":
        """Negate the permission."""
        return NotPermission(self)


class OrPermission(Permission):
    """OR combination of permissions."""

    def __init__(self, left: Permission, right: Permission) -> None:
        self.left = left
        self.right = right

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        left_result = self.left(ctx, record)
        if left_result:
            return left_result
        return self.right(ctx, record)


class AndPermission(Permission):
    """AND combination of permissions."""

    def __init__(self, left: Permission, right: Permission) -> None:
        self.left = left
        self.right = right

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        left_result = self.left(ctx, record)
        if not left_result:
            return left_result
        return self.right(ctx, record)


class NotPermission(Permission):
    """Negation of a permission."""

    def __init__(self, permission: Permission) -> None:
        self.permission = permission

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        result = self.permission(ctx, record)
        return PermissionResult(not result.allowed, result.reason)


# ─────────────────────────────────────────────────────────────────
# Permission Presets
# ─────────────────────────────────────────────────────────────────


class AllowAll(Permission):
    """Allow everyone, including anonymous users."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        return PermissionResult(True)


class AllowNone(Permission):
    """Deny everyone."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        return PermissionResult(False, "Access denied")


class AllowAuthenticated(Permission):
    """Allow only authenticated users."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        if ctx.user is None:
            return PermissionResult(False, "Authentication required")
        return PermissionResult(True)


class AllowVerified(Permission):
    """Allow only email-verified users."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        if ctx.user is None:
            return PermissionResult(False, "Authentication required")
        if not getattr(ctx.user, "email_verified", False):
            return PermissionResult(False, "Email verification required")
        return PermissionResult(True)


class AllowPublished(Permission):
    """Allow access only to published records."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        if record is None:
            return PermissionResult(True)  # Can't check without record
        if getattr(record, "published", False):
            return PermissionResult(True)
        return PermissionResult(False, "Resource not published")


class OwnerOnly(Permission):
    """Allow only the owner of the record."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        if ctx.user is None:
            return PermissionResult(False, "Authentication required")
        if record is None:
            return PermissionResult(True)  # Can't check without record

        owner = getattr(record, "owner", None)
        if owner is None:
            return PermissionResult(True)  # No owner restriction

        user_id = ctx.user.id if hasattr(ctx.user, "id") else str(ctx.user)
        if owner == user_id:
            return PermissionResult(True)

        return PermissionResult(False, "Only the owner can perform this action")


class HasRoles(Permission):
    """Allow users with specific roles."""

    def __init__(self, *roles: str, require_all: bool = False) -> None:
        """Initialize with required roles.

        Args:
            *roles: Role names to check
            require_all: If True, user must have all roles. If False, any role suffices.
        """
        self.roles = set(roles)
        self.require_all = require_all

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        if ctx.user is None:
            return PermissionResult(False, "Authentication required")

        user_roles = set(getattr(ctx.user, "roles", []) or [])

        if self.require_all:
            if self.roles.issubset(user_roles):
                return PermissionResult(True)
            missing = self.roles - user_roles
            return PermissionResult(False, f"Missing required roles: {missing}")
        else:
            if self.roles & user_roles:
                return PermissionResult(True)
            return PermissionResult(False, f"Requires one of roles: {self.roles}")


class DenyAnonymous(Permission):
    """Deny anonymous (unauthenticated) users."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        if ctx.user is None:
            return PermissionResult(False, "Anonymous access denied")
        return PermissionResult(True)


class DenyUnverified(Permission):
    """Deny unverified users."""

    def __call__(self, ctx: "RequestContext", record: Any = None) -> PermissionResult:
        if ctx.user is None:
            return PermissionResult(False, "Authentication required")
        if not getattr(ctx.user, "email_verified", False):
            return PermissionResult(False, "Email verification required")
        return PermissionResult(True)


# ─────────────────────────────────────────────────────────────────
# Preset Instances for Easy Use
# ─────────────────────────────────────────────────────────────────


class AllowPresets:
    """Collection of allow permission presets.

    Usage:
        from surdantic import allow

        @Model.read
        def can_read(ctx):
            return allow.all()
    """

    @staticmethod
    def all() -> Permission:
        """Allow everyone."""
        return AllowAll()

    @staticmethod
    def none() -> Permission:
        """Deny everyone."""
        return AllowNone()

    @staticmethod
    def authenticated() -> Permission:
        """Allow authenticated users only."""
        return AllowAuthenticated()

    @staticmethod
    def verified() -> Permission:
        """Allow email-verified users only."""
        return AllowVerified()

    @staticmethod
    def published() -> Permission:
        """Allow access to published records only."""
        return AllowPublished()


class DenyPresets:
    """Collection of deny permission presets.

    Usage:
        from surdantic import deny

        @Model.read
        def can_read(ctx):
            return ~deny.anonymous()
    """

    @staticmethod
    def anonymous() -> Permission:
        """Deny anonymous users."""
        return DenyAnonymous()

    @staticmethod
    def unverified() -> Permission:
        """Deny unverified users."""
        return DenyUnverified()


def roles(*role_names: str, require_all: bool = False) -> Permission:
    """Create a role-based permission check.

    Args:
        *role_names: Roles that are allowed
        require_all: If True, user must have all roles

    Returns:
        Permission that checks for roles

    Usage:
        @Model.write
        def can_write(ctx):
            return roles("admin", "editor")
    """
    return HasRoles(*role_names, require_all=require_all)


def owner_only() -> Permission:
    """Create an owner-only permission check.

    Returns:
        Permission that only allows record owners

    Usage:
        @Model.update
        def can_update(ctx):
            return owner_only()
    """
    return OwnerOnly()


# Export preset instances
allow = AllowPresets()
deny = DenyPresets()


async def check_permission(
    permission: Permission | Any,
    ctx: "RequestContext",
    record: Any = None,
) -> PermissionResult:
    """Check a permission rule.

    Args:
        permission: Permission instance or callable
        ctx: Request context
        record: Optional record being accessed

    Returns:
        PermissionResult
    """
    if isinstance(permission, Permission):
        return permission(ctx, record)

    # Handle callable permission functions
    if callable(permission):
        result = permission(ctx)
        if isinstance(result, PermissionResult):
            return result
        if isinstance(result, Permission):
            return result(ctx, record)
        if isinstance(result, bool):
            return PermissionResult(result)

        # Async function support
        import asyncio

        if asyncio.iscoroutine(result):
            result = await result
            if isinstance(result, PermissionResult):
                return result
            if isinstance(result, Permission):
                return result(ctx, record)
            if isinstance(result, bool):
                return PermissionResult(result)

    return PermissionResult(False, "Invalid permission configuration")
