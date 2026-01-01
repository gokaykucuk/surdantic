"""Surdantic: A Pydantic-first Python framework for SurrealDB.

Auto-generate REST APIs, SSE subscriptions, authentication, and background workers
from your Pydantic models.
"""

from surdantic.app import Surdantic
from surdantic.model.base import Model
from surdantic.model.fields import Field, Relation
from surdantic.auth.model import Auth
from surdantic.auth.permissions import allow, deny, roles, owner_only
from surdantic.worker.decorator import worker
from surdantic.config import SurdanticConfig
from surdantic.db import SurrealClient
from surdantic.exceptions import (
    SurdanticError,
    NotFoundError,
    ValidationError,
    PermissionDeniedError,
    UnauthorizedError,
    ConflictError,
    TooManyRequestsError,
)
from surdantic.api.filters import field_filter, exclude_fields, only_fields
from surdantic.worker.queue import Queue

__version__ = "0.1.0"
__all__ = [
    # Core
    "Surdantic",
    "SurdanticConfig",
    "SurrealClient",
    # Model
    "Model",
    "Field",
    "Relation",
    "Auth",
    # Auth
    "allow",
    "deny",
    "roles",
    "owner_only",
    # Filters
    "field_filter",
    "exclude_fields",
    "only_fields",
    # Worker
    "worker",
    "Queue",
    # Exceptions
    "SurdanticError",
    "NotFoundError",
    "ValidationError",
    "PermissionDeniedError",
    "UnauthorizedError",
    "ConflictError",
    "TooManyRequestsError",
]
