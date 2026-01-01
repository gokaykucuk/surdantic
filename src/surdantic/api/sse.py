"""SSE (Server-Sent Events) support for Surdantic."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any, AsyncGenerator

from sse_starlette.sse import EventSourceResponse
from starlette.requests import Request
from starlette.routing import Route

from surdantic.api.context import RequestContext
from surdantic.auth.permissions import check_permission
from surdantic.exceptions import PermissionDeniedError, UnauthorizedError

if TYPE_CHECKING:
    from surdantic.config import SurdanticConfig
    from surdantic.db import SurrealClient
    from surdantic.model.base import Model

logger = logging.getLogger(__name__)


class SSEGenerator:
    """Generate SSE endpoints for models."""

    def __init__(
        self,
        model: type["Model"],
        config: "SurdanticConfig",
        db: "SurrealClient",
    ) -> None:
        self.model = model
        self.config = config
        self.db = db
        self._live_query_id: str | None = None

    def _get_user_from_request(self, request: Request) -> Any:
        """Extract authenticated user from request."""
        if hasattr(request, "state") and hasattr(request.state, "user"):
            return request.state.user
        return None

    def _create_context(self, request: Request) -> RequestContext:
        """Create request context."""
        return RequestContext(
            request=request,
            user=self._get_user_from_request(request),
            db=self.db,
            settings=self.config,
        )

    async def _check_read_permission(
        self,
        ctx: RequestContext,
        record: Any = None,
    ) -> bool:
        """Check if user can read the record."""
        permissions = getattr(self.model, "_permissions", {})
        permission = permissions.get("read")

        if permission is None:
            return True  # Default allow read

        try:
            result = await check_permission(permission, ctx, record)
            return bool(result)
        except PermissionDeniedError:
            return False

    async def _apply_sse_filters(
        self,
        record: Any,
        event_type: str,
        ctx: RequestContext,
    ) -> Any:
        """Apply SSE filters to a record.

        Args:
            record: The record to filter
            event_type: Type of event (create, update, delete)
            ctx: Request context

        Returns:
            Filtered record or None to skip the event
        """
        sse_filters = getattr(self.model, "_sse_filters", [])

        result = record
        for filter_func in sse_filters:
            if callable(filter_func):
                result = await filter_func(result, event_type, ctx)
                if result is None:
                    return None

        return result

    async def _event_generator(
        self,
        request: Request,
        ctx: RequestContext,
        filters: dict[str, Any],
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Generate SSE events from SurrealDB LIVE query.

        Args:
            request: The HTTP request
            ctx: Request context
            filters: Optional filters to apply

        Yields:
            SSE event dictionaries
        """
        table = self.model._get_table_name()

        # Create a queue for events
        event_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

        async def handle_live_event(event: dict[str, Any]) -> None:
            """Handle a live query event from SurrealDB."""
            await event_queue.put(event)

        try:
            # Start live query
            self._live_query_id = await self.db.live(table, handle_live_event)
            logger.info(f"Started LIVE query for {table}: {self._live_query_id}")

            # Send initial connection event
            yield {
                "event": "connected",
                "data": json.dumps({"message": f"Connected to {table} stream"}),
            }

            while True:
                # Check if client disconnected
                if await request.is_disconnected():
                    break

                try:
                    # Wait for event with timeout
                    event = await asyncio.wait_for(event_queue.get(), timeout=30.0)

                    # Parse event
                    action = event.get("action", "")
                    result = event.get("result", {})

                    # Map SurrealDB actions to our event types
                    event_type_map = {
                        "CREATE": "create",
                        "UPDATE": "update",
                        "DELETE": "delete",
                    }
                    event_type = event_type_map.get(action, action.lower())

                    # Create model instance
                    if result and isinstance(result, dict):
                        try:
                            record = self.model._from_db(result)
                        except Exception:
                            record = result
                    else:
                        record = result

                    # Apply filters
                    if filters:
                        # Check if record matches filters
                        matches = True
                        for key, value in filters.items():
                            record_value = getattr(record, key, None) if hasattr(record, key) else result.get(key)
                            if record_value != value:
                                matches = False
                                break
                        if not matches:
                            continue

                    # Check read permission
                    if not await self._check_read_permission(ctx, record):
                        continue

                    # Apply SSE filters
                    filtered_record = await self._apply_sse_filters(record, event_type, ctx)
                    if filtered_record is None:
                        continue

                    # Serialize record
                    if hasattr(filtered_record, "model_dump"):
                        data = filtered_record.model_dump()
                    elif isinstance(filtered_record, dict):
                        data = filtered_record
                    else:
                        data = {"id": str(filtered_record)}

                    yield {
                        "event": event_type,
                        "data": json.dumps(data, default=str),
                    }

                except asyncio.TimeoutError:
                    # Send heartbeat to keep connection alive
                    yield {"event": "heartbeat", "data": "ping"}

        except Exception as e:
            logger.error(f"SSE stream error: {e}")
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)}),
            }

        finally:
            # Kill live query on disconnect
            if self._live_query_id:
                try:
                    await self.db.kill(self._live_query_id)
                    logger.info(f"Killed LIVE query: {self._live_query_id}")
                except Exception as e:
                    logger.error(f"Error killing LIVE query: {e}")
                self._live_query_id = None

    async def _handle_sse(self, request: Request) -> EventSourceResponse:
        """Handle SSE subscription request."""
        ctx = self._create_context(request)

        # Check authentication if required
        permissions = getattr(self.model, "_permissions", {})
        if "subscribe" in permissions or "read" in permissions:
            if ctx.user is None:
                # Allow token in query param for SSE
                token = request.query_params.get("token")
                if token:
                    # TODO: Validate token and set user
                    pass
                else:
                    raise UnauthorizedError("Authentication required for subscription")

        # Parse filters from query params
        filters: dict[str, Any] = {}
        for key, value in request.query_params.items():
            if key.startswith("filter[") and key.endswith("]"):
                filter_key = key[7:-1]
                # Parse boolean and numeric values
                if value.lower() == "true":
                    filters[filter_key] = True
                elif value.lower() == "false":
                    filters[filter_key] = False
                else:
                    try:
                        filters[filter_key] = int(value)
                    except ValueError:
                        filters[filter_key] = value

        return EventSourceResponse(
            self._event_generator(request, ctx, filters),
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    def generate_routes(self) -> list[Route]:
        """Generate SSE routes for the model.

        Returns:
            List of Starlette Route objects
        """
        prefix = self.model._get_url_prefix()
        disabled = getattr(self.model._config, "disabled_endpoints", []) or []

        if "subscribe" in disabled:
            return []

        return [
            Route(
                f"{prefix}/sse",
                self._handle_sse,
                methods=["GET"],
                name=f"{self.model.__name__.lower()}_sse",
            ),
        ]


class CustomSSEChannel:
    """A custom SSE channel not tied to a model."""

    def __init__(
        self,
        path: str,
        handler: Any,
        config: "SurdanticConfig",
        db: "SurrealClient",
    ) -> None:
        self.path = path
        self.handler = handler
        self.config = config
        self.db = db

    def _create_context(self, request: Request) -> RequestContext:
        """Create request context."""
        user = None
        if hasattr(request, "state") and hasattr(request.state, "user"):
            user = request.state.user
        return RequestContext(
            request=request,
            user=user,
            db=self.db,
            settings=self.config,
        )

    async def _handle_sse(self, request: Request) -> EventSourceResponse:
        """Handle SSE request."""
        ctx = self._create_context(request)

        # Extract path params
        path_params = dict(request.path_params)

        async def event_generator() -> AsyncGenerator[dict[str, Any], None]:
            """Wrap the user's handler."""
            try:
                async for event in self.handler(ctx=ctx, **path_params):
                    if isinstance(event, dict):
                        yield event
                    elif hasattr(event, "model_dump"):
                        yield {
                            "event": "message",
                            "data": json.dumps(event.model_dump(), default=str),
                        }
                    else:
                        yield {
                            "event": "message",
                            "data": json.dumps(event, default=str),
                        }
            except Exception as e:
                logger.error(f"Custom SSE channel error: {e}")
                yield {
                    "event": "error",
                    "data": json.dumps({"error": str(e)}),
                }

        return EventSourceResponse(event_generator())

    def generate_route(self) -> Route:
        """Generate the SSE route.

        Returns:
            Starlette Route object
        """
        return Route(
            self.path,
            self._handle_sse,
            methods=["GET"],
            name=f"sse_{self.handler.__name__}",
        )
