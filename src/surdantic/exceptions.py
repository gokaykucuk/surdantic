"""Core exceptions for Surdantic."""

from typing import Any


class SurdanticError(Exception):
    """Base exception for all Surdantic errors."""

    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str = "An internal error occurred",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        self.details = details or {}
        super().__init__(message)

    def to_dict(self) -> dict[str, Any]:
        """Convert exception to JSON-serializable dict."""
        result: dict[str, Any] = {
            "error": self.error_code,
            "message": self.message,
        }
        if self.details:
            result["details"] = self.details
        return result


class NotFoundError(SurdanticError):
    """Resource not found."""

    status_code = 404
    error_code = "NOT_FOUND"

    def __init__(
        self,
        message: str = "Resource not found",
        resource_type: str | None = None,
        resource_id: str | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if resource_type:
            details["resource_type"] = resource_type
        if resource_id:
            details["resource_id"] = resource_id
        super().__init__(message, details)


class ValidationError(SurdanticError):
    """Validation failed."""

    status_code = 400
    error_code = "VALIDATION_ERROR"

    def __init__(
        self,
        message: str = "Validation failed",
        errors: list[dict[str, Any]] | dict[str, Any] | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if errors:
            if isinstance(errors, list):
                details["errors"] = errors
            else:
                details["errors"] = [errors]
        super().__init__(message, details)


class PermissionDeniedError(SurdanticError):
    """Permission denied."""

    status_code = 403
    error_code = "PERMISSION_DENIED"

    def __init__(
        self,
        message: str = "Permission denied",
        action: str | None = None,
        resource: str | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if action:
            details["action"] = action
        if resource:
            details["resource"] = resource
        super().__init__(message, details)


class UnauthorizedError(SurdanticError):
    """Authentication required."""

    status_code = 401
    error_code = "UNAUTHORIZED"

    def __init__(
        self,
        message: str = "Authentication required",
    ) -> None:
        super().__init__(message)


class ConflictError(SurdanticError):
    """Resource conflict."""

    status_code = 409
    error_code = "CONFLICT"

    def __init__(
        self,
        message: str = "Resource conflict",
        field: str | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if field:
            details["field"] = field
        super().__init__(message, details)


class TooManyRequestsError(SurdanticError):
    """Rate limit exceeded."""

    status_code = 429
    error_code = "TOO_MANY_REQUESTS"

    def __init__(
        self,
        message: str = "Too many requests",
        retry_after: int | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if retry_after:
            details["retry_after"] = retry_after
        super().__init__(message, details)


class ConfigurationError(SurdanticError):
    """Configuration error."""

    status_code = 500
    error_code = "CONFIGURATION_ERROR"


class DatabaseError(SurdanticError):
    """Database operation failed."""

    status_code = 500
    error_code = "DATABASE_ERROR"


class ConnectionError(DatabaseError):
    """Database connection failed."""

    error_code = "CONNECTION_ERROR"


class QueryError(DatabaseError):
    """Query execution failed."""

    error_code = "QUERY_ERROR"


class JobError(SurdanticError):
    """Background job error."""

    status_code = 500
    error_code = "JOB_ERROR"


class JobRetryError(JobError):
    """Signal that a job should be retried."""

    error_code = "JOB_RETRY"

    def __init__(
        self,
        message: str = "Job should be retried",
        delay: int | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if delay:
            details["delay"] = delay
        super().__init__(message, details)
