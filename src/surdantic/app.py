"""Main Surdantic application class."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Callable, TypeVar

from starlette.applications import Starlette
from starlette.middleware import Middleware as StarletteMiddleware
from starlette.routing import Route

from surdantic.api.auth_routes import AuthRouteGenerator
from surdantic.api.routes import RouteGenerator
from surdantic.api.sse import CustomSSEChannel, SSEGenerator
from surdantic.auth.jwt import JWTManager
from surdantic.config import SurdanticConfig
from surdantic.db import SurrealClient
from surdantic.middleware.base import MiddlewarePipeline
from surdantic.middleware.builtins import (
    AuthMiddleware,
    CORSMiddleware,
    ErrorHandlerMiddleware,
    TimingMiddleware,
)
from surdantic.model.base import Model, _model_registry
from surdantic.worker.queue import Queue

if TYPE_CHECKING:
    from surdantic.auth.model import Auth

T = TypeVar("T", bound=Model)

logger = logging.getLogger(__name__)


class Surdantic:
    """Main application class for Surdantic.

    Create a Surdantic application:

        from surdantic import Surdantic, Model

        app = Surdantic(
            surreal_url="ws://localhost:8000/rpc",
            surreal_namespace="myapp",
            surreal_database="main",
        )

        class Post(Model):
            title: str
            content: str

        app.register(Post)
        app.run()
    """

    def __init__(
        self,
        *,
        surreal_url: str | None = None,
        surreal_namespace: str | None = None,
        surreal_database: str | None = None,
        surreal_user: str | None = None,
        surreal_password: str | None = None,
        config: SurdanticConfig | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the Surdantic application.

        Args:
            surreal_url: SurrealDB WebSocket URL
            surreal_namespace: SurrealDB namespace
            surreal_database: SurrealDB database name
            surreal_user: SurrealDB username
            surreal_password: SurrealDB password
            config: Full configuration object (overrides individual params)
            **kwargs: Additional config overrides
        """
        # Build config
        if config:
            self.config = config
        else:
            config_dict: dict[str, Any] = {}
            if surreal_url:
                config_dict["surreal_url"] = surreal_url
            if surreal_namespace:
                config_dict["surreal_namespace"] = surreal_namespace
            if surreal_database:
                config_dict["surreal_database"] = surreal_database
            if surreal_user:
                config_dict["surreal_user"] = surreal_user
            if surreal_password:
                config_dict["surreal_password"] = surreal_password
            config_dict.update(kwargs)
            self.config = SurdanticConfig(**config_dict)

        # Initialize components
        self.db = SurrealClient(self.config)
        self.jwt_manager = JWTManager(self.config)
        self.queue = Queue(self.db)
        self.middleware = MiddlewarePipeline()

        # Model and user tracking
        self._models: list[type[Model]] = []
        self._user_model: type["Auth"] | None = None
        self._custom_sse_channels: list[CustomSSEChannel] = []
        self._custom_routes: list[Route] = []

        # Starlette app (created on first access)
        self._starlette_app: Starlette | None = None

        # Register database with model registry
        _model_registry.set_db(self.db)

    def register(self, *models: type[Model]) -> None:
        """Register models with the application.

        Args:
            *models: Model classes to register
        """
        from surdantic.auth.model import Auth

        for model in models:
            self._models.append(model)

            # Check if this is the auth/user model
            if issubclass(model, Auth) and model is not Auth:
                self._user_model = model

            logger.debug(f"Registered model: {model.__name__}")

    def middleware_decorator(
        self,
        func: Callable | None = None,
        *,
        priority: int = 50,
        models: list[type[Model]] | None = None,
        actions: list[str] | None = None,
    ) -> Callable:
        """Decorator to add middleware to the application.

        Usage:
            @app.middleware
            async def my_middleware(request, call_next):
                response = await call_next(request)
                return response

            @app.middleware(priority=100, models=[Post])
            async def post_middleware(request, call_next):
                response = await call_next(request)
                return response
        """

        def decorator(f: Callable) -> Callable:
            self.middleware.add(f, priority=priority, models=models, actions=actions)
            return f

        if func is not None:
            return decorator(func)
        return decorator

    # Alias for decorator
    def add_middleware(
        self,
        func: Callable | None = None,
        *,
        priority: int = 50,
        models: list[type[Model]] | None = None,
        actions: list[str] | None = None,
    ) -> Callable:
        """Add middleware to the application."""
        return self.middleware_decorator(func, priority=priority, models=models, actions=actions)

    def sse_channel(self, path: str) -> Callable:
        """Decorator to create a custom SSE channel.

        Usage:
            @app.sse_channel("/notifications")
            async def notification_stream(ctx):
                async for event in get_notifications(ctx.user):
                    yield event
        """

        def decorator(func: Callable) -> Callable:
            channel = CustomSSEChannel(path, func, self.config, self.db)
            self._custom_sse_channels.append(channel)
            return func

        return decorator

    def route(self, path: str, methods: list[str] | None = None) -> Callable:
        """Decorator to add a custom route.

        Usage:
            @app.route("/health", methods=["GET"])
            async def health_check(request):
                return JSONResponse({"status": "ok"})
        """
        methods = methods or ["GET"]

        def decorator(func: Callable) -> Callable:
            route = Route(path, func, methods=methods, name=func.__name__)
            self._custom_routes.append(route)
            return func

        return decorator

    def _build_routes(self) -> list[Route]:
        """Build all routes for the application."""
        routes: list[Route] = []

        # Auth routes (if user model exists)
        if self._user_model:
            auth_generator = AuthRouteGenerator(
                self._user_model,
                self.config,
                self.db,
                self.jwt_manager,
            )
            routes.extend(auth_generator.generate_routes())

        # Model routes
        for model in self._models:
            route_generator = RouteGenerator(
                model,
                self.config,
                self.db,
                self.queue,
                self.jwt_manager,
            )
            routes.extend(route_generator.generate_routes())

            # SSE routes
            sse_generator = SSEGenerator(model, self.config, self.db)
            routes.extend(sse_generator.generate_routes())

        # Custom SSE channels
        for channel in self._custom_sse_channels:
            routes.append(channel.generate_route())

        # Custom routes
        routes.extend(self._custom_routes)

        return routes

    @property
    def starlette(self) -> Starlette:
        """Get the underlying Starlette application."""
        if self._starlette_app is None:
            self._starlette_app = self._create_starlette_app()
        return self._starlette_app

    def _create_starlette_app(self) -> Starlette:
        """Create the Starlette ASGI application."""
        routes = self._build_routes()

        # Build Starlette middleware stack
        starlette_middleware: list[StarletteMiddleware] = []

        # Add CORS middleware
        from starlette.middleware.cors import CORSMiddleware as StarletteCORS

        starlette_middleware.append(
            StarletteMiddleware(
                StarletteCORS,
                allow_origins=self.config.cors_origins,
                allow_credentials=self.config.cors_allow_credentials,
                allow_methods=["*"],
                allow_headers=["*"],
            )
        )

        # Create Starlette app
        app = Starlette(
            debug=self.config.debug,
            routes=routes,
            middleware=starlette_middleware,
            on_startup=[self._on_startup],
            on_shutdown=[self._on_shutdown],
        )

        # Add auth middleware as Starlette middleware
        if self._user_model:
            @app.middleware("http")
            async def auth_middleware(request: Any, call_next: Callable) -> Any:
                auth = AuthMiddleware(self.jwt_manager, self._user_model)  # type: ignore
                return await auth(request, call_next)

        return app

    async def _on_startup(self) -> None:
        """Called when the application starts."""
        logger.info("Starting Surdantic application...")

        # Connect to database
        await self.db.connect()

        # Initialize job queue
        await self.queue.initialize()

        logger.info("Surdantic application started")

    async def _on_shutdown(self) -> None:
        """Called when the application shuts down."""
        logger.info("Shutting down Surdantic application...")

        # Disconnect from database
        await self.db.disconnect()

        logger.info("Surdantic application stopped")

    def run(
        self,
        host: str | None = None,
        port: int | None = None,
        reload: bool = False,
        workers: int = 1,
        log_level: str | None = None,
    ) -> None:
        """Run the application using Uvicorn.

        Args:
            host: Host to bind to
            port: Port to bind to
            reload: Enable auto-reload for development
            workers: Number of worker processes
            log_level: Logging level
        """
        import uvicorn

        uvicorn.run(
            self.starlette,
            host=host or self.config.host,
            port=port or self.config.port,
            reload=reload,
            workers=workers,
            log_level=log_level or self.config.log_level.lower(),
        )

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """ASGI interface."""
        return self.starlette(*args, **kwargs)
