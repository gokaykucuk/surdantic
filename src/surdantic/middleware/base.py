"""Base middleware classes for Surdantic."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Awaitable

from starlette.requests import Request
from starlette.responses import Response

if TYPE_CHECKING:
    from surdantic.model.base import Model


# Type alias for middleware call_next function
CallNext = Callable[[Request], Awaitable[Response]]


class Middleware(ABC):
    """Base class for Surdantic middleware.

    Subclass this to create custom middleware:

        class MyMiddleware(Middleware):
            async def __call__(self, request: Request, call_next: CallNext) -> Response:
                # Pre-processing
                response = await call_next(request)
                # Post-processing
                return response
    """

    # Priority for ordering (higher runs first)
    priority: int = 50

    # Optional: only apply to specific models
    models: list[type["Model"]] | None = None

    # Optional: only apply to specific actions
    actions: list[str] | None = None

    @abstractmethod
    async def __call__(self, request: Request, call_next: CallNext) -> Response:
        """Process the request.

        Args:
            request: The incoming request
            call_next: Function to call the next middleware/handler

        Returns:
            The response
        """
        pass

    def should_apply(self, request: Request, model: type["Model"] | None = None) -> bool:
        """Check if this middleware should apply to the request.

        Args:
            request: The incoming request
            model: The model being accessed (if any)

        Returns:
            True if middleware should apply
        """
        # Check model filter
        if self.models is not None and model is not None:
            if model not in self.models:
                return False

        # Check action filter
        if self.actions is not None:
            # Determine action from HTTP method
            method_to_action = {
                "GET": "read",
                "POST": "create",
                "PUT": "update",
                "PATCH": "update",
                "DELETE": "delete",
            }
            action = method_to_action.get(request.method, "unknown")
            if action not in self.actions:
                return False

        return True


@dataclass
class MiddlewareEntry:
    """A middleware entry in the pipeline."""

    middleware: Middleware | Callable[[Request, CallNext], Awaitable[Response]]
    priority: int = 50
    models: list[type["Model"]] | None = None
    actions: list[str] | None = None


@dataclass
class MiddlewarePipeline:
    """Pipeline of middleware to execute."""

    entries: list[MiddlewareEntry] = field(default_factory=list)

    def add(
        self,
        middleware: Middleware | Callable[[Request, CallNext], Awaitable[Response]],
        priority: int = 50,
        models: list[type["Model"]] | None = None,
        actions: list[str] | None = None,
    ) -> None:
        """Add middleware to the pipeline.

        Args:
            middleware: The middleware to add
            priority: Execution priority (higher runs first)
            models: Optional model filter
            actions: Optional action filter
        """
        # Extract priority from middleware class if available
        if hasattr(middleware, "priority"):
            priority = middleware.priority

        entry = MiddlewareEntry(
            middleware=middleware,
            priority=priority,
            models=models,
            actions=actions,
        )

        # Insert sorted by priority (descending)
        inserted = False
        for i, existing in enumerate(self.entries):
            if priority > existing.priority:
                self.entries.insert(i, entry)
                inserted = True
                break

        if not inserted:
            self.entries.append(entry)

    def _build_chain(
        self,
        request: Request,
        handler: Callable[[Request], Awaitable[Response]],
        model: type["Model"] | None = None,
    ) -> Callable[[Request], Awaitable[Response]]:
        """Build the middleware chain.

        Args:
            request: The incoming request
            handler: The final handler
            model: The model being accessed

        Returns:
            The chain entry point
        """
        chain = handler

        # Build chain in reverse order (last added runs first)
        for entry in reversed(self.entries):
            middleware = entry.middleware

            # Check if this middleware should apply
            should_apply = True

            if entry.models is not None and model is not None:
                if model not in entry.models:
                    should_apply = False

            if entry.actions is not None:
                method_to_action = {
                    "GET": "read",
                    "POST": "create",
                    "PUT": "update",
                    "PATCH": "update",
                    "DELETE": "delete",
                }
                action = method_to_action.get(request.method, "unknown")
                if action not in entry.actions:
                    should_apply = False

            if not should_apply:
                continue

            # Create the next step in the chain
            current_chain = chain
            if isinstance(middleware, Middleware):
                async def make_middleware_step(
                    m: Middleware = middleware,
                    next_step: Callable = current_chain,
                ) -> Callable:
                    async def step(r: Request) -> Response:
                        return await m(r, next_step)
                    return step
                chain = make_middleware_step(middleware, current_chain)  # type: ignore
            else:
                async def make_func_step(
                    m: Callable = middleware,
                    next_step: Callable = current_chain,
                ) -> Callable:
                    async def step(r: Request) -> Response:
                        return await m(r, next_step)
                    return step
                chain = make_func_step(middleware, current_chain)  # type: ignore

        return chain

    async def execute(
        self,
        request: Request,
        handler: Callable[[Request], Awaitable[Response]],
        model: type["Model"] | None = None,
    ) -> Response:
        """Execute the middleware pipeline.

        Args:
            request: The incoming request
            handler: The final handler
            model: The model being accessed

        Returns:
            The response
        """
        chain = self._build_chain(request, handler, model)
        return await chain(request)


def middleware_decorator(
    priority: int = 50,
    models: list[type["Model"]] | None = None,
    actions: list[str] | None = None,
) -> Callable:
    """Decorator to create middleware from a function.

    Usage:
        @app.middleware
        async def my_middleware(request, call_next):
            response = await call_next(request)
            return response

        @app.middleware(priority=100, models=[Post])
        async def my_middleware(request, call_next):
            response = await call_next(request)
            return response
    """

    def decorator(func: Callable) -> Callable:
        # Store metadata on the function
        func._middleware_priority = priority  # type: ignore
        func._middleware_models = models  # type: ignore
        func._middleware_actions = actions  # type: ignore
        return func

    return decorator
