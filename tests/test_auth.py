"""Tests for the authentication system."""

import pytest
from unittest.mock import MagicMock

from surdantic import Model
from surdantic.auth.model import Auth
from surdantic.auth.jwt import JWTManager
from surdantic.config import SurdanticConfig
from surdantic.exceptions import UnauthorizedError, ValidationError


class TestUser(Auth):
    """Test user model - Auth already inherits from Model."""

    email: str
    username: str

    class Config:
        auth = {
            "login_fields": ["email", "username"],
            "password_min_length": 8,
        }


class TestJWTManager:
    """Tests for JWT token management."""

    @pytest.fixture
    def jwt_manager(self):
        config = SurdanticConfig(jwt_secret="test-secret")
        return JWTManager(config)

    def test_create_access_token(self, jwt_manager):
        """Test creating an access token."""
        token = jwt_manager.create_access_token("user:123", {"roles": ["admin"]})

        assert isinstance(token, str)
        assert len(token) > 0

    def test_create_refresh_token(self, jwt_manager):
        """Test creating a refresh token."""
        token = jwt_manager.create_refresh_token("user:123")

        assert isinstance(token, str)
        assert jwt_manager.is_refresh_token(token)

    def test_decode_token(self, jwt_manager):
        """Test decoding a token."""
        token = jwt_manager.create_access_token("user:123", {"roles": ["admin"]})
        payload = jwt_manager.decode_token(token)

        assert payload["sub"] == "user:123"
        assert payload["type"] == "access"
        assert payload["roles"] == ["admin"]

    def test_get_user_id_from_token(self, jwt_manager):
        """Test extracting user ID from token."""
        token = jwt_manager.create_access_token("user:456")
        user_id = jwt_manager.get_user_id_from_token(token)

        assert user_id == "user:456"

    def test_decode_invalid_token(self, jwt_manager):
        """Test decoding an invalid token raises error."""
        with pytest.raises(UnauthorizedError):
            jwt_manager.decode_token("invalid-token")

    def test_refresh_access_token(self, jwt_manager):
        """Test refreshing tokens."""
        refresh_token = jwt_manager.create_refresh_token("user:123")
        new_access, new_refresh = jwt_manager.refresh_access_token(refresh_token)

        assert isinstance(new_access, str)
        assert isinstance(new_refresh, str)
        assert jwt_manager.is_access_token(new_access)
        assert jwt_manager.is_refresh_token(new_refresh)

    def test_cannot_refresh_with_access_token(self, jwt_manager):
        """Test that access tokens cannot be used for refresh."""
        access_token = jwt_manager.create_access_token("user:123")

        with pytest.raises(UnauthorizedError):
            jwt_manager.refresh_access_token(access_token)


class TestAuthModel:
    """Tests for the Auth model mixin."""

    def test_set_password(self):
        """Test setting password."""
        user = TestUser(email="test@example.com", username="testuser")
        user.set_password("secure123")

        assert user.password_hash is not None
        assert user.password_hash != "secure123"

    def test_verify_password(self):
        """Test password verification."""
        user = TestUser(email="test@example.com", username="testuser")
        user.set_password("mypass12")

        assert user.verify_password("mypass12") is True
        assert user.verify_password("wrongpwd") is False

    def test_password_validation_length(self):
        """Test password minimum length validation."""
        user = TestUser(email="test@example.com", username="testuser")

        with pytest.raises(ValidationError):
            user.set_password("short")  # Less than 8 chars

    def test_roles(self):
        """Test role management."""
        user = TestUser(email="test@example.com", username="testuser")

        assert user.has_role("admin") is False

        user.add_role("admin")
        assert user.has_role("admin") is True
        assert user.has_any_role("admin", "user") is True
        assert user.has_all_roles("admin", "user") is False

        user.add_role("user")
        assert user.has_all_roles("admin", "user") is True

        user.remove_role("admin")
        assert user.has_role("admin") is False

    def test_email_verification_token(self):
        """Test email verification token generation."""
        user = TestUser(email="test@example.com", username="testuser")
        token = user.generate_email_verification_token()

        assert len(token) > 0
        assert user.email_verification_token == token

    def test_password_reset_token(self):
        """Test password reset token generation."""
        user = TestUser(email="test@example.com", username="testuser")
        token = user.generate_password_reset_token()

        assert len(token) > 0
        assert user.password_reset_token == token
        assert user.password_reset_expires is not None
