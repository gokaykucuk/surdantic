"""Route generator for Surdantic models."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from surdantic.api.context import RequestContext
from surdantic.api.handlers import ModelHandlers
from surdantic.exceptions import SurdanticError

if TYPE_CHECKING:
    from surdantic.config import SurdanticConfig
    from surdantic.db import SurrealClient
    from surdantic.model.base import Model
    from surdantic.worker.queue import Queue

logger = logging.getLogger(__name__)


class RouteGenerator:
    """Generate Starlette routes for a model."""

    def __init__(
        self,
        model: type["Model"],
        config: "SurdanticConfig",
        db: "SurrealClient",
        queue: "Queue | None" = None,
        jwt_manager: Any = None,
    ) -> None:
        self.model = model
        self.config = config
        self.db = db
        self.queue = queue
        self.jwt_manager = jwt_manager
        self.handlers = ModelHandlers(model)

    def _get_user_from_request(self, request: Request) -> Any:
        """Extract authenticated user from request."""
        # Check for user set by auth middleware
        if hasattr(request.state, "user"):
            return request.state.user
        return None

    def _create_context(self, request: Request) -> RequestContext:
        """Create request context."""
        return RequestContext(
            request=request,
            user=self._get_user_from_request(request),
            db=self.db,
            queue=self.queue,
            settings=self.config,
        )

    async def _parse_query_params(self, request: Request) -> dict[str, Any]:
        """Parse query parameters for list endpoint."""
        params = dict(request.query_params)

        result: dict[str, Any] = {
            "page": int(params.get("page", 1)),
            "per_page": min(
                int(params.get("per_page", self.config.default_page_size)),
                self.config.max_page_size,
            ),
            "sort": params.get("sort"),
            "filters": {},
            "fields": None,
            "include": None,
        }

        # Parse fields
        if "fields" in params:
            result["fields"] = [f.strip() for f in params["fields"].split(",")]

        # Parse include
        if "include" in params:
            result["include"] = [i.strip() for i in params["include"].split(",")]

        # Parse filters (filter[field]=value or filter[field][op]=value)
        for key, value in params.items():
            if key.startswith("filter[") and key.endswith("]"):
                # Extract filter parts
                filter_key = key[7:-1]
                if "][" in filter_key:
                    # Operator format: filter[field][op]=value
                    parts = filter_key.split("][")
                    field = parts[0]
                    op = parts[1]
                    result["filters"][f"{field}__{op}"] = value
                else:
                    # Simple format: filter[field]=value
                    result["filters"][field] = value

        return result

    def _error_response(self, error: Exception) -> JSONResponse:
        """Convert exception to JSON response."""
        if isinstance(error, SurdanticError):
            return JSONResponse(
                error.to_dict(),
                status_code=error.status_code,
            )

        logger.exception("Unhandled error: %s", error)
        return JSONResponse(
            {"error": "INTERNAL_ERROR", "message": str(error)},
            status_code=500,
        )

    async def _handle_create(self, request: Request) -> JSONResponse:
        """Handle POST request to create a record."""
        try:
            ctx = self._create_context(request)
            body = await request.json()
            result = await self.handlers.create(body, ctx)

            # Convert to serializable format
            if hasattr(result, "model_dump"):
                result = result.model_dump()

            return JSONResponse(result, status_code=201)
        except Exception as e:
            return self._error_response(e)

    async def _handle_list(self, request: Request) -> JSONResponse:
        """Handle GET request to list records."""
        try:
            ctx = self._create_context(request)
            params = await self._parse_query_params(request)
            result = await self.handlers.list(ctx, **params)
            return JSONResponse(result)
        except Exception as e:
            return self._error_response(e)

    async def _handle_read(self, request: Request) -> JSONResponse:
        """Handle GET request to read a single record."""
        try:
            ctx = self._create_context(request)
            record_id = request.path_params["id"]

            # Parse include
            include = None
            if "include" in request.query_params:
                include = [i.strip() for i in request.query_params["include"].split(",")]

            result = await self.handlers.read(record_id, ctx, include=include)

            # Convert to serializable format
            if hasattr(result, "model_dump"):
                result = result.model_dump()

            return JSONResponse(result)
        except Exception as e:
            return self._error_response(e)

    async def _handle_update(self, request: Request) -> JSONResponse:
        """Handle PATCH request to update a record."""
        try:
            ctx = self._create_context(request)
            record_id = request.path_params["id"]
            body = await request.json()
            result = await self.handlers.update(record_id, body, ctx)

            # Convert to serializable format
            if hasattr(result, "model_dump"):
                result = result.model_dump()

            return JSONResponse(result)
        except Exception as e:
            return self._error_response(e)

    async def _handle_replace(self, request: Request) -> JSONResponse:
        """Handle PUT request to replace a record."""
        try:
            ctx = self._create_context(request)
            record_id = request.path_params["id"]
            body = await request.json()
            result = await self.handlers.replace(record_id, body, ctx)

            # Convert to serializable format
            if hasattr(result, "model_dump"):
                result = result.model_dump()

            return JSONResponse(result)
        except Exception as e:
            return self._error_response(e)

    async def _handle_delete(self, request: Request) -> JSONResponse:
        """Handle DELETE request to delete a record."""
        try:
            ctx = self._create_context(request)
            record_id = request.path_params["id"]
            result = await self.handlers.delete(record_id, ctx)
            return JSONResponse(result)
        except Exception as e:
            return self._error_response(e)

    def generate_routes(self) -> list[Route]:
        """Generate all routes for the model.

        Returns:
            List of Starlette Route objects
        """
        prefix = self.model._get_url_prefix()
        disabled = getattr(self.model._config, "disabled_endpoints", []) or []
        names = getattr(self.model._config, "endpoint_names", {}) or {}

        routes: list[Route] = []

        # Create endpoint
        if "create" not in disabled:
            routes.append(
                Route(
                    prefix,
                    self._handle_create,
                    methods=["POST"],
                    name=f"{self.model.__name__.lower()}_{names.get('create', 'create')}",
                )
            )

        # List endpoint
        if "list" not in disabled:
            routes.append(
                Route(
                    prefix,
                    self._handle_list,
                    methods=["GET"],
                    name=f"{self.model.__name__.lower()}_{names.get('list', 'list')}",
                )
            )

        # Read endpoint
        if "read" not in disabled:
            routes.append(
                Route(
                    f"{prefix}/{{id}}",
                    self._handle_read,
                    methods=["GET"],
                    name=f"{self.model.__name__.lower()}_{names.get('read', 'read')}",
                )
            )

        # Update endpoint (PATCH)
        if "update" not in disabled:
            routes.append(
                Route(
                    f"{prefix}/{{id}}",
                    self._handle_update,
                    methods=["PATCH"],
                    name=f"{self.model.__name__.lower()}_{names.get('update', 'update')}",
                )
            )

        # Replace endpoint (PUT)
        if "replace" not in disabled:
            routes.append(
                Route(
                    f"{prefix}/{{id}}",
                    self._handle_replace,
                    methods=["PUT"],
                    name=f"{self.model.__name__.lower()}_{names.get('replace', 'replace')}",
                )
            )

        # Delete endpoint
        if "delete" not in disabled:
            routes.append(
                Route(
                    f"{prefix}/{{id}}",
                    self._handle_delete,
                    methods=["DELETE"],
                    name=f"{self.model.__name__.lower()}_{names.get('delete', 'delete')}",
                )
            )

        # Custom endpoints
        custom_endpoints = getattr(self.model, "_custom_endpoints", [])
        for endpoint in custom_endpoints:
            method = endpoint["method"]
            path = endpoint["path"]
            handler = endpoint["handler"]

            async def make_handler(h: Any = handler) -> Any:
                async def custom_handler(request: Request) -> JSONResponse:
                    try:
                        ctx = self._create_context(request)
                        # Extract path params
                        kwargs = dict(request.path_params)

                        # Add body for POST/PUT/PATCH
                        if request.method in ("POST", "PUT", "PATCH"):
                            try:
                                kwargs["data"] = await request.json()
                            except json.JSONDecodeError:
                                kwargs["data"] = {}

                        result = await h(ctx=ctx, **kwargs)

                        if hasattr(result, "model_dump"):
                            result = result.model_dump()

                        return JSONResponse(result)
                    except Exception as e:
                        return self._error_response(e)

                return custom_handler

            routes.append(
                Route(
                    path,
                    make_handler(handler),
                    methods=[method],
                    name=f"{self.model.__name__.lower()}_custom_{handler.__name__}",
                )
            )

        return routes
