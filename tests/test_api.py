"""Tests for the API layer."""

import pytest
from unittest.mock import AsyncMock, MagicMock
from starlette.testclient import TestClient
from starlette.requests import Request

from surdantic import Surdantic, Model, SurdanticConfig
from surdantic.api.context import RequestContext
from surdantic.api.handlers import ModelHandlers


class Post(Model):
    """Test post model."""

    title: str
    content: str = ""
    published: bool = False


class TestRequestContext:
    """Tests for RequestContext."""

    def test_properties(self):
        """Test context properties."""
        request = MagicMock(spec=Request)
        user = MagicMock()
        user.id = "user:123"
        user.roles = ["member", "admin"]

        ctx = RequestContext(
            request=request,
            user=user,
        )

        assert ctx.is_authenticated is True
        assert ctx.user_id == "user:123"
        assert ctx.user_roles == ["member", "admin"]

    def test_anonymous_user(self):
        """Test context with anonymous user."""
        request = MagicMock(spec=Request)

        ctx = RequestContext(request=request, user=None)

        assert ctx.is_authenticated is False
        assert ctx.user_id is None
        assert ctx.user_roles == []

    def test_has_role(self):
        """Test role checking."""
        request = MagicMock(spec=Request)
        user = MagicMock()
        user.roles = ["member", "admin"]

        ctx = RequestContext(request=request, user=user)

        assert ctx.has_role("admin") is True
        assert ctx.has_role("superuser") is False
        assert ctx.has_any_role("editor", "admin") is True

    def test_is_owner(self):
        """Test ownership checking."""
        request = MagicMock(spec=Request)
        user = MagicMock()
        user.id = "user:123"

        ctx = RequestContext(request=request, user=user)

        record = MagicMock()
        record.owner = "user:123"
        assert ctx.is_owner(record) is True

        record.owner = "user:456"
        assert ctx.is_owner(record) is False

    def test_extra_data(self):
        """Test extra context data."""
        request = MagicMock(spec=Request)
        ctx = RequestContext(request=request)

        ctx.set("custom", "value")
        assert ctx.get("custom") == "value"
        assert ctx.get("missing", "default") == "default"


class TestModelHandlers:
    """Tests for ModelHandlers."""

    @pytest.fixture
    def handlers(self):
        """Create handlers instance."""
        return ModelHandlers(Post)

    @pytest.fixture
    def mock_ctx(self):
        """Create mock context."""
        ctx = MagicMock(spec=RequestContext)
        ctx.user = None
        ctx.user_id = None
        return ctx

    @pytest.fixture
    def authenticated_ctx(self):
        """Create authenticated context."""
        ctx = MagicMock(spec=RequestContext)
        ctx.user = MagicMock()
        ctx.user.id = "user:123"
        ctx.user_id = "user:123"
        ctx.user.roles = []
        return ctx

    @pytest.mark.asyncio
    async def test_create_requires_auth(self, handlers, mock_ctx):
        """Test that create requires authentication."""
        from surdantic.exceptions import PermissionDeniedError

        with pytest.raises(PermissionDeniedError):
            await handlers.create({"title": "Test"}, mock_ctx)


class TestSurdanticApp:
    """Tests for the main Surdantic application."""

    def test_create_app(self):
        """Test creating a Surdantic app."""
        app = Surdantic(
            surreal_url="ws://localhost:8000/rpc",
            surreal_namespace="test",
            surreal_database="test",
        )

        assert app.config.surreal_url == "ws://localhost:8000/rpc"
        assert app.config.surreal_namespace == "test"

    def test_register_model(self):
        """Test registering models."""
        app = Surdantic(
            surreal_url="ws://localhost:8000/rpc",
            surreal_namespace="test",
            surreal_database="test",
        )

        app.register(Post)

        assert Post in app._models

    def test_custom_route(self):
        """Test custom route decorator."""
        app = Surdantic(
            surreal_url="ws://localhost:8000/rpc",
            surreal_namespace="test",
            surreal_database="test",
        )

        @app.route("/health", methods=["GET"])
        async def health(request):
            return {"status": "ok"}

        assert len(app._custom_routes) == 1
        assert app._custom_routes[0].path == "/health"

    def test_sse_channel(self):
        """Test SSE channel decorator."""
        app = Surdantic(
            surreal_url="ws://localhost:8000/rpc",
            surreal_namespace="test",
            surreal_database="test",
        )

        @app.sse_channel("/notifications")
        async def notifications(ctx):
            yield {"event": "test"}

        assert len(app._custom_sse_channels) == 1
        assert app._custom_sse_channels[0].path == "/notifications"

    def test_middleware_decorator(self):
        """Test middleware decorator."""
        app = Surdantic(
            surreal_url="ws://localhost:8000/rpc",
            surreal_namespace="test",
            surreal_database="test",
        )

        @app.add_middleware(priority=100)
        async def test_middleware(request, call_next):
            return await call_next(request)

        assert len(app.middleware.entries) == 1
