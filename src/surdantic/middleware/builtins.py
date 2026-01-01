"""Built-in middleware for Surdantic."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from surdantic.exceptions import SurdanticError
from surdantic.middleware.base import CallNext, Middleware

if TYPE_CHECKING:
    from surdantic.auth.jwt import JWTManager
    from surdantic.config import SurdanticConfig
    from surdantic.model.base import Model

logger = logging.getLogger(__name__)


class TimingMiddleware(Middleware):
    """Add timing information to responses."""

    priority = 100  # Run early to capture full request time

    async def __call__(self, request: Request, call_next: CallNext) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - start

        response.headers["X-Response-Time"] = f"{duration:.4f}s"
        return response


class ErrorHandlerMiddleware(Middleware):
    """Global error handling middleware."""

    priority = 99  # Run very early to catch all errors

    async def __call__(self, request: Request, call_next: CallNext) -> Response:
        try:
            return await call_next(request)
        except SurdanticError as e:
            return JSONResponse(
                e.to_dict(),
                status_code=e.status_code,
            )
        except Exception as e:
            logger.exception("Unhandled error: %s", e)
            return JSONResponse(
                {"error": "INTERNAL_ERROR", "message": "An internal error occurred"},
                status_code=500,
            )


class CORSMiddleware(Middleware):
    """CORS handling middleware."""

    priority = 98  # Run early

    def __init__(
        self,
        allow_origins: list[str] | None = None,
        allow_methods: list[str] | None = None,
        allow_headers: list[str] | None = None,
        allow_credentials: bool = True,
        max_age: int = 600,
    ) -> None:
        self.allow_origins = allow_origins or ["*"]
        self.allow_methods = allow_methods or ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
        self.allow_headers = allow_headers or ["*"]
        self.allow_credentials = allow_credentials
        self.max_age = max_age

    async def __call__(self, request: Request, call_next: CallNext) -> Response:
        origin = request.headers.get("origin", "")

        # Handle preflight requests
        if request.method == "OPTIONS":
            response = Response(status_code=204)
        else:
            response = await call_next(request)

        # Set CORS headers
        if "*" in self.allow_origins:
            response.headers["Access-Control-Allow-Origin"] = origin or "*"
        elif origin in self.allow_origins:
            response.headers["Access-Control-Allow-Origin"] = origin

        if self.allow_credentials:
            response.headers["Access-Control-Allow-Credentials"] = "true"

        response.headers["Access-Control-Allow-Methods"] = ", ".join(self.allow_methods)
        response.headers["Access-Control-Allow-Headers"] = ", ".join(self.allow_headers)
        response.headers["Access-Control-Max-Age"] = str(self.max_age)

        return response


class AuthMiddleware(Middleware):
    """Authentication middleware that extracts and validates JWT tokens."""

    priority = 90  # Run after error handling but before other middleware

    def __init__(
        self,
        jwt_manager: "JWTManager",
        user_model: type["Model"],
    ) -> None:
        self.jwt_manager = jwt_manager
        self.user_model = user_model

    async def __call__(self, request: Request, call_next: CallNext) -> Response:
        # Initialize request state
        if not hasattr(request, "state"):
            request.state = type("State", (), {})()
        request.state.user = None

        # Get authorization header
        auth_header = request.headers.get("Authorization", "")

        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
            try:
                # Decode and validate token
                user_id = self.jwt_manager.get_user_id_from_token(token)

                # Load user from database
                user = await self.user_model.get(user_id)
                if user is not None:
                    request.state.user = user
            except Exception as e:
                # Log but don't fail - let endpoints decide if auth is required
                logger.debug(f"Auth token validation failed: {e}")

        return await call_next(request)


class RequestLoggingMiddleware(Middleware):
    """Log all incoming requests."""

    priority = 95

    def __init__(self, log_body: bool = False) -> None:
        self.log_body = log_body

    async def __call__(self, request: Request, call_next: CallNext) -> Response:
        start = time.perf_counter()

        # Log request
        user_id = "anonymous"
        if hasattr(request, "state") and hasattr(request.state, "user") and request.state.user:
            user_id = getattr(request.state.user, "id", "unknown")

        logger.info(f"[{user_id}] {request.method} {request.url.path}")

        if self.log_body and request.method in ("POST", "PUT", "PATCH"):
            try:
                body = await request.body()
                logger.debug(f"Request body: {body[:500]}")  # Limit body size
            except Exception:
                pass

        response = await call_next(request)

        duration = time.perf_counter() - start
        logger.info(
            f"[{user_id}] {request.method} {request.url.path} "
            f"-> {response.status_code} ({duration:.3f}s)"
        )

        return response


class RateLimitMiddleware(Middleware):
    """Simple in-memory rate limiting middleware."""

    priority = 85

    def __init__(
        self,
        limit: int = 100,
        window: int = 60,
    ) -> None:
        """Initialize rate limiter.

        Args:
            limit: Maximum requests per window
            window: Window size in seconds
        """
        self.limit = limit
        self.window = window
        self._requests: dict[str, list[float]] = {}

    def _get_client_id(self, request: Request) -> str:
        """Get client identifier for rate limiting."""
        # Use user ID if authenticated, otherwise IP
        if hasattr(request, "state") and hasattr(request.state, "user") and request.state.user:
            return f"user:{request.state.user.id}"

        # Get client IP
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return f"ip:{forwarded.split(',')[0].strip()}"

        client = request.client
        if client:
            return f"ip:{client.host}"

        return "unknown"

    def _cleanup_old_requests(self, client_id: str, now: float) -> None:
        """Remove expired request timestamps."""
        if client_id in self._requests:
            cutoff = now - self.window
            self._requests[client_id] = [
                t for t in self._requests[client_id] if t > cutoff
            ]

    async def __call__(self, request: Request, call_next: CallNext) -> Response:
        client_id = self._get_client_id(request)
        now = time.time()

        # Cleanup old requests
        self._cleanup_old_requests(client_id, now)

        # Check rate limit
        if client_id not in self._requests:
            self._requests[client_id] = []

        if len(self._requests[client_id]) >= self.limit:
            from surdantic.exceptions import TooManyRequestsError

            retry_after = int(self.window - (now - self._requests[client_id][0]))
            error = TooManyRequestsError(
                f"Rate limit exceeded. Try again in {retry_after} seconds.",
                retry_after=retry_after,
            )
            response = JSONResponse(error.to_dict(), status_code=429)
            response.headers["Retry-After"] = str(retry_after)
            return response

        # Record this request
        self._requests[client_id].append(now)

        response = await call_next(request)

        # Add rate limit headers
        remaining = self.limit - len(self._requests[client_id])
        response.headers["X-RateLimit-Limit"] = str(self.limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(int(now + self.window))

        return response
