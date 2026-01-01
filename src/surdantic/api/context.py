"""Request context for Surdantic API."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from starlette.requests import Request

    from surdantic.db import SurrealClient
    from surdantic.worker.queue import Queue


@dataclass
class RequestContext:
    """Context object passed to all handlers, hooks, and permission checks.

    Contains information about the current request, authenticated user,
    database connection, and job queue.
    """

    request: "Request"
    user: Any = None
    db: "SurrealClient | None" = None
    queue: "Queue | None" = None
    settings: Any = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_authenticated(self) -> bool:
        """Check if user is authenticated."""
        return self.user is not None

    @property
    def user_id(self) -> str | None:
        """Get the authenticated user's ID."""
        if self.user is None:
            return None
        return getattr(self.user, "id", None) or str(self.user)

    @property
    def user_roles(self) -> list[str]:
        """Get the authenticated user's roles."""
        if self.user is None:
            return []
        return getattr(self.user, "roles", []) or []

    def has_role(self, role: str) -> bool:
        """Check if user has a specific role."""
        return role in self.user_roles

    def has_any_role(self, *roles: str) -> bool:
        """Check if user has any of the specified roles."""
        return bool(set(roles) & set(self.user_roles))

    def is_owner(self, record: Any) -> bool:
        """Check if user owns a record."""
        if self.user is None:
            return False
        owner = getattr(record, "owner", None)
        if owner is None:
            return True  # No owner restriction
        return owner == self.user_id

    def get(self, key: str, default: Any = None) -> Any:
        """Get extra context value."""
        return self.extra.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Set extra context value."""
        self.extra[key] = value
