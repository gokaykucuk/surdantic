"""Input/output field filters for Surdantic API."""

from __future__ import annotations

from functools import wraps
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from surdantic.api.context import RequestContext


def field_filter(
    *,
    only: list[str] | None = None,
    exclude: list[str] | None = None,
    roles_except: list[str] | None = None,
) -> Callable[..., Any]:
    """Decorator to filter fields in input/output.

    Args:
        only: Only include these fields
        exclude: Exclude these fields
        roles_except: Roles that bypass the filter

    Returns:
        Decorator function

    Usage:
        @User.output
        @field_filter(exclude=["password_hash", "email"], roles_except=["admin"])
        def filter_user_output(user, ctx):
            return user
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def wrapper(data: Any, ctx: "RequestContext") -> Any:
            # Check if user bypasses filter
            if roles_except and ctx.user:
                user_roles = set(getattr(ctx.user, "roles", []) or [])
                if user_roles & set(roles_except):
                    return func(data, ctx)

                # Also check for "self" - user accessing their own data
                if "self" in roles_except:
                    if hasattr(data, "id") and hasattr(ctx.user, "id"):
                        if data.id == ctx.user.id:
                            return func(data, ctx)

            # Apply field filtering
            result = func(data, ctx)

            if result is None:
                return None

            # If result is a Pydantic model
            if hasattr(result, "model_copy"):
                if only:
                    return result.model_copy(include=set(only))
                if exclude:
                    return result.model_copy(exclude=set(exclude))
                return result

            # If result is a dict
            if isinstance(result, dict):
                if only:
                    return {k: v for k, v in result.items() if k in only}
                if exclude:
                    return {k: v for k, v in result.items() if k not in exclude}
                return result

            return result

        return wrapper

    return decorator


def exclude_fields(*fields: str, roles_except: list[str] | None = None) -> Callable[..., Any]:
    """Decorator to exclude specific fields from output.

    Args:
        *fields: Field names to exclude
        roles_except: Roles that see all fields

    Returns:
        Decorator function

    Usage:
        @User.output
        @exclude_fields("password_hash", "secret_key")
        def filter_user_output(user, ctx):
            return user
    """
    return field_filter(exclude=list(fields), roles_except=roles_except)


def only_fields(*fields: str, roles_except: list[str] | None = None) -> Callable[..., Any]:
    """Decorator to only include specific fields in output.

    Args:
        *fields: Field names to include
        roles_except: Roles that see all fields

    Returns:
        Decorator function

    Usage:
        @Post.input("create")
        @only_fields("title", "content", "tags")
        def filter_post_create(data, ctx):
            return data
    """
    return field_filter(only=list(fields), roles_except=roles_except)


class InputFilter:
    """Process input data for a model action."""

    def __init__(
        self,
        only: list[str] | None = None,
        exclude: list[str] | None = None,
        transform: Callable[[dict[str, Any], "RequestContext"], dict[str, Any]] | None = None,
    ):
        self.only = only
        self.exclude = exclude
        self.transform = transform

    def apply(self, data: dict[str, Any], ctx: "RequestContext") -> dict[str, Any]:
        """Apply the filter to input data."""
        result = data.copy()

        # Apply field restrictions
        if self.only:
            result = {k: v for k, v in result.items() if k in self.only}
        if self.exclude:
            result = {k: v for k, v in result.items() if k not in self.exclude}

        # Apply transform
        if self.transform:
            result = self.transform(result, ctx)

        return result


class OutputFilter:
    """Process output data for a model action."""

    def __init__(
        self,
        only: list[str] | None = None,
        exclude: list[str] | None = None,
        transform: Callable[[Any, "RequestContext"], Any] | None = None,
        roles_bypass: list[str] | None = None,
    ):
        self.only = only
        self.exclude = exclude
        self.transform = transform
        self.roles_bypass = roles_bypass

    def apply(self, data: Any, ctx: "RequestContext") -> Any:
        """Apply the filter to output data."""
        # Check if role bypasses filter
        if self.roles_bypass and ctx.user:
            user_roles = set(getattr(ctx.user, "roles", []) or [])
            if user_roles & set(self.roles_bypass):
                if self.transform:
                    return self.transform(data, ctx)
                return data

        # Apply transform first
        result = self.transform(data, ctx) if self.transform else data

        if result is None:
            return None

        # Apply field restrictions
        if hasattr(result, "model_dump"):
            # Pydantic model
            dump = result.model_dump()
            if self.only:
                dump = {k: v for k, v in dump.items() if k in self.only}
            if self.exclude:
                dump = {k: v for k, v in dump.items() if k not in self.exclude}
            return dump

        if isinstance(result, dict):
            if self.only:
                return {k: v for k, v in result.items() if k in self.only}
            if self.exclude:
                return {k: v for k, v in result.items() if k not in self.exclude}

        return result


async def apply_input_filter(
    model: type,
    action: str,
    data: dict[str, Any],
    ctx: "RequestContext",
) -> dict[str, Any]:
    """Apply input filters for a model action.

    Args:
        model: The model class
        action: The action (create, update, etc.)
        data: Input data
        ctx: Request context

    Returns:
        Filtered input data
    """
    filters = getattr(model, "_input_filters", {})

    # Check for action-specific filter
    filter_func = filters.get(action) or filters.get("default")

    if filter_func:
        if callable(filter_func):
            result = filter_func(data, ctx)
            # Handle async
            if hasattr(result, "__await__"):
                result = await result
            return result

    return data


async def apply_output_filter(
    model: type,
    action: str,
    data: Any,
    ctx: "RequestContext",
) -> Any:
    """Apply output filters for a model action.

    Args:
        model: The model class
        action: The action (read, list, etc.)
        data: Output data
        ctx: Request context

    Returns:
        Filtered output data
    """
    filters = getattr(model, "_output_filters", {})

    # Check for action-specific filter
    filter_func = filters.get(action) or filters.get("default")

    if filter_func:
        if callable(filter_func):
            result = filter_func(data, ctx)
            # Handle async
            if hasattr(result, "__await__"):
                result = await result
            return result

    # Default: convert to dict excluding hidden fields and sensitive data
    if hasattr(data, "model_dump"):
        return data.model_dump(
            exclude={"password_hash", "password_reset_token", "email_verification_token"}
        )

    return data
