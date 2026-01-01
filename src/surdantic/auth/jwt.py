"""JWT token management for Surdantic."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from surdantic.config import SurdanticConfig
from surdantic.exceptions import UnauthorizedError


class JWTManager:
    """JWT token manager for authentication."""

    def __init__(self, config: SurdanticConfig) -> None:
        self.config = config
        self.secret = config.jwt_secret
        self.algorithm = config.jwt_algorithm
        self.access_expiry = config.jwt_expiry
        self.refresh_expiry = config.jwt_refresh_expiry

    def create_access_token(
        self,
        user_id: str,
        claims: dict[str, Any] | None = None,
    ) -> str:
        """Create a new access token.

        Args:
            user_id: The user ID to encode in the token
            claims: Additional claims to include

        Returns:
            Encoded JWT token string
        """
        now = datetime.now(timezone.utc)
        payload = {
            "sub": user_id,
            "type": "access",
            "iat": now,
            "exp": now + timedelta(seconds=self.access_expiry),
            **(claims or {}),
        }
        return jwt.encode(payload, self.secret, algorithm=self.algorithm)

    def create_refresh_token(
        self,
        user_id: str,
        claims: dict[str, Any] | None = None,
    ) -> str:
        """Create a new refresh token.

        Args:
            user_id: The user ID to encode in the token
            claims: Additional claims to include

        Returns:
            Encoded JWT refresh token string
        """
        now = datetime.now(timezone.utc)
        payload = {
            "sub": user_id,
            "type": "refresh",
            "iat": now,
            "exp": now + timedelta(seconds=self.refresh_expiry),
            **(claims or {}),
        }
        return jwt.encode(payload, self.secret, algorithm=self.algorithm)

    def decode_token(self, token: str) -> dict[str, Any]:
        """Decode and verify a JWT token.

        Args:
            token: The JWT token to decode

        Returns:
            Decoded token payload

        Raises:
            UnauthorizedError: If token is invalid or expired
        """
        try:
            payload = jwt.decode(token, self.secret, algorithms=[self.algorithm])
            return payload
        except jwt.ExpiredSignatureError:
            raise UnauthorizedError("Token has expired")
        except jwt.InvalidTokenError as e:
            raise UnauthorizedError(f"Invalid token: {e}")

    def get_user_id_from_token(self, token: str) -> str:
        """Extract user ID from a token.

        Args:
            token: The JWT token

        Returns:
            The user ID (sub claim)

        Raises:
            UnauthorizedError: If token is invalid
        """
        payload = self.decode_token(token)
        user_id = payload.get("sub")
        if not user_id:
            raise UnauthorizedError("Token missing subject claim")
        return user_id

    def is_access_token(self, token: str) -> bool:
        """Check if token is an access token.

        Args:
            token: The JWT token

        Returns:
            True if it's an access token
        """
        try:
            payload = self.decode_token(token)
            return payload.get("type") == "access"
        except UnauthorizedError:
            return False

    def is_refresh_token(self, token: str) -> bool:
        """Check if token is a refresh token.

        Args:
            token: The JWT token

        Returns:
            True if it's a refresh token
        """
        try:
            payload = self.decode_token(token)
            return payload.get("type") == "refresh"
        except UnauthorizedError:
            return False

    def refresh_access_token(self, refresh_token: str) -> tuple[str, str]:
        """Create new access and refresh tokens from a refresh token.

        Args:
            refresh_token: The refresh token

        Returns:
            Tuple of (new_access_token, new_refresh_token)

        Raises:
            UnauthorizedError: If refresh token is invalid
        """
        payload = self.decode_token(refresh_token)

        if payload.get("type") != "refresh":
            raise UnauthorizedError("Invalid token type for refresh")

        user_id = payload.get("sub")
        if not user_id:
            raise UnauthorizedError("Token missing subject claim")

        # Extract any additional claims (excluding reserved ones)
        reserved = {"sub", "type", "iat", "exp", "nbf"}
        extra_claims = {k: v for k, v in payload.items() if k not in reserved}

        new_access = self.create_access_token(user_id, extra_claims)
        new_refresh = self.create_refresh_token(user_id, extra_claims)

        return new_access, new_refresh
