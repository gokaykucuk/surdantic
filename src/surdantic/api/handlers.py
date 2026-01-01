"""Default CRUD handlers for Surdantic models."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Generic, TypeVar

from surdantic.api.context import RequestContext
from surdantic.api.filters import apply_input_filter, apply_output_filter
from surdantic.auth.permissions import check_permission
from surdantic.exceptions import (
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)

if TYPE_CHECKING:
    from surdantic.model.base import Model

T = TypeVar("T", bound="Model")


class ModelHandlers(Generic[T]):
    """Default CRUD handlers for a model.

    These handlers provide the standard create, read, update, delete, and list
    operations. They can be overridden by setting custom handlers on the model.
    """

    def __init__(self, model: type[T]) -> None:
        self.model = model

    async def _check_permission(
        self,
        action: str,
        ctx: RequestContext,
        record: Any = None,
    ) -> None:
        """Check if the action is allowed.

        Args:
            action: The action (read, create, update, delete)
            ctx: Request context
            record: Optional record being accessed

        Raises:
            PermissionDeniedError: If permission denied
        """
        permissions = getattr(self.model, "_permissions", {})
        permission = permissions.get(action)

        if permission is None:
            # Default: require authentication for mutations
            if action in ("create", "update", "delete"):
                if ctx.user is None:
                    raise PermissionDeniedError("Authentication required", action=action)
            return

        result = await check_permission(permission, ctx, record)
        if not result:
            raise PermissionDeniedError(result.reason or "Permission denied", action=action)

    async def create(self, data: dict[str, Any], ctx: RequestContext) -> T:
        """Create a new record.

        Args:
            data: Record data
            ctx: Request context

        Returns:
            Created model instance
        """
        # Check permission
        await self._check_permission("create", ctx)

        # Check for custom handler
        handlers = getattr(self.model, "_handlers", {})
        if "create" in handlers:
            return await handlers["create"](data, ctx)

        # Apply input filter
        filtered_data = await apply_input_filter(self.model, "create", data, ctx)

        # Validate with Pydantic
        try:
            # Create instance to validate (without saving)
            _ = self.model.model_validate(filtered_data)
        except Exception as e:
            raise ValidationError(str(e))

        # Create record
        owner = ctx.user_id
        record = await self.model.create(owner=owner, **filtered_data)

        # Apply output filter
        return await apply_output_filter(self.model, "create", record, ctx)

    async def list(
        self,
        ctx: RequestContext,
        page: int = 1,
        per_page: int = 20,
        sort: str | None = None,
        filters: dict[str, Any] | None = None,
        fields: list[str] | None = None,
        include: list[str] | None = None,
    ) -> dict[str, Any]:
        """List records with pagination.

        Args:
            ctx: Request context
            page: Page number
            per_page: Items per page
            sort: Sort expression (e.g., "-created_at,title")
            filters: Filter conditions
            fields: Fields to select
            include: Relations to include

        Returns:
            Paginated results
        """
        # Check permission
        await self._check_permission("read", ctx)

        # Check for custom handler
        handlers = getattr(self.model, "_handlers", {})
        if "list" in handlers:
            return await handlers["list"](
                ctx,
                page=page,
                per_page=per_page,
                sort=sort,
                filters=filters,
            )

        # Build query
        query = self.model.query()

        # Apply filters
        if filters:
            query = query.filter(**filters)

        # Apply sorting
        if sort:
            sort_exprs = []
            for part in sort.split(","):
                part = part.strip()
                if part:
                    sort_exprs.append(part)
            if sort_exprs:
                query = query.order_by(*sort_exprs)
        else:
            # Default sort by created_at descending
            query = query.order_by("-created_at")

        # Apply field selection
        if fields:
            query = query.select(*fields)

        # Apply includes
        if include:
            query = query.include(*include)

        # Execute with pagination
        result = await query.paginate(page, per_page)

        # Apply output filter to each item
        filtered_items = []
        for item in result.items:
            # Check read permission for each item
            try:
                await self._check_permission("read", ctx, item)
                filtered_item = await apply_output_filter(self.model, "list", item, ctx)
                filtered_items.append(filtered_item)
            except PermissionDeniedError:
                # Skip items the user can't read
                continue

        return {
            "items": filtered_items,
            "total": result.total,
            "page": result.page,
            "per_page": result.per_page,
            "pages": result.pages,
            "has_next": result.has_next,
            "has_prev": result.has_prev,
        }

    async def read(
        self,
        record_id: str,
        ctx: RequestContext,
        include: list[str] | None = None,
    ) -> T:
        """Read a single record.

        Args:
            record_id: Record ID
            ctx: Request context
            include: Relations to include

        Returns:
            Model instance
        """
        # Check for custom handler
        handlers = getattr(self.model, "_handlers", {})
        if "read" in handlers:
            return await handlers["read"](record_id, ctx)

        # Get record
        record = await self.model.get(record_id, include=include)
        if record is None:
            raise NotFoundError(
                f"{self.model.__name__} not found",
                resource_type=self.model.__name__,
                resource_id=record_id,
            )

        # Check permission
        await self._check_permission("read", ctx, record)

        # Apply output filter
        return await apply_output_filter(self.model, "read", record, ctx)

    async def update(
        self,
        record_id: str,
        data: dict[str, Any],
        ctx: RequestContext,
    ) -> T:
        """Update a record.

        Args:
            record_id: Record ID
            data: Update data
            ctx: Request context

        Returns:
            Updated model instance
        """
        # Get record
        record = await self.model.get(record_id)
        if record is None:
            raise NotFoundError(
                f"{self.model.__name__} not found",
                resource_type=self.model.__name__,
                resource_id=record_id,
            )

        # Check permission
        await self._check_permission("update", ctx, record)

        # Check for custom handler
        handlers = getattr(self.model, "_handlers", {})
        if "update" in handlers:
            return await handlers["update"](record_id, data, ctx)

        # Apply input filter
        filtered_data = await apply_input_filter(self.model, "update", data, ctx)

        # Update fields
        for key, value in filtered_data.items():
            if hasattr(record, key):
                setattr(record, key, value)

        # Save
        await record.save()

        # Apply output filter
        return await apply_output_filter(self.model, "update", record, ctx)

    async def replace(
        self,
        record_id: str,
        data: dict[str, Any],
        ctx: RequestContext,
    ) -> T:
        """Replace a record (full update).

        Args:
            record_id: Record ID
            data: Complete record data
            ctx: Request context

        Returns:
            Updated model instance
        """
        # Get record
        record = await self.model.get(record_id)
        if record is None:
            raise NotFoundError(
                f"{self.model.__name__} not found",
                resource_type=self.model.__name__,
                resource_id=record_id,
            )

        # Check permission
        await self._check_permission("update", ctx, record)

        # Check for custom handler
        handlers = getattr(self.model, "_handlers", {})
        if "replace" in handlers:
            return await handlers["replace"](record_id, data, ctx)

        # Apply input filter
        filtered_data = await apply_input_filter(self.model, "update", data, ctx)

        # Preserve immutable fields
        filtered_data["id"] = record.id
        filtered_data["created_at"] = record.created_at
        filtered_data["owner"] = record.owner

        # Update all fields
        for key, value in filtered_data.items():
            if hasattr(record, key):
                setattr(record, key, value)

        # Save
        await record.save()

        # Apply output filter
        return await apply_output_filter(self.model, "replace", record, ctx)

    async def delete(
        self,
        record_id: str,
        ctx: RequestContext,
    ) -> dict[str, Any]:
        """Delete a record.

        Args:
            record_id: Record ID
            ctx: Request context

        Returns:
            Success message
        """
        # Get record
        record = await self.model.get(record_id)
        if record is None:
            raise NotFoundError(
                f"{self.model.__name__} not found",
                resource_type=self.model.__name__,
                resource_id=record_id,
            )

        # Check permission
        await self._check_permission("delete", ctx, record)

        # Check for custom handler
        handlers = getattr(self.model, "_handlers", {})
        if "delete" in handlers:
            return await handlers["delete"](record_id, ctx)

        # Delete
        await record.delete()

        return {"deleted": True, "id": record_id}
