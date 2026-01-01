"""Authentication routes for Surdantic."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from surdantic.api.context import RequestContext
from surdantic.auth.jwt import JWTManager
from surdantic.exceptions import (
    SurdanticError,
    UnauthorizedError,
    ValidationError,
)

if TYPE_CHECKING:
    from surdantic.auth.model import Auth
    from surdantic.config import SurdanticConfig
    from surdantic.db import SurrealClient

logger = logging.getLogger(__name__)


class AuthRouteGenerator:
    """Generate authentication routes."""

    def __init__(
        self,
        user_model: type["Auth"],
        config: "SurdanticConfig",
        db: "SurrealClient",
        jwt_manager: JWTManager,
    ) -> None:
        self.user_model = user_model
        self.config = config
        self.db = db
        self.jwt_manager = jwt_manager

    def _create_context(self, request: Request) -> RequestContext:
        """Create request context."""
        user = getattr(request.state, "user", None) if hasattr(request, "state") else None
        return RequestContext(
            request=request,
            user=user,
            db=self.db,
            settings=self.config,
        )

    def _error_response(self, error: Exception) -> JSONResponse:
        """Convert exception to JSON response."""
        if isinstance(error, SurdanticError):
            return JSONResponse(
                error.to_dict(),
                status_code=error.status_code,
            )

        logger.exception("Auth error: %s", error)
        return JSONResponse(
            {"error": "INTERNAL_ERROR", "message": str(error)},
            status_code=500,
        )

    async def _handle_register(self, request: Request) -> JSONResponse:
        """Handle user registration."""
        try:
            body = await request.json()

            # Extract password
            password = body.pop("password", None)
            if not password:
                raise ValidationError("Password is required")

            # Register user
            user = await self.user_model.register(password=password, **body)

            # Generate tokens
            user_id = str(user.id)
            access_token = self.jwt_manager.create_access_token(
                user_id,
                {"roles": user.roles or []},
            )
            refresh_token = self.jwt_manager.create_refresh_token(user_id)

            # Return user and tokens
            user_data = user.model_dump(
                exclude={"password_hash", "password_reset_token", "email_verification_token"}
            )

            return JSONResponse({
                "user": user_data,
                "access_token": access_token,
                "refresh_token": refresh_token,
                "token_type": "bearer",
            }, status_code=201)

        except Exception as e:
            return self._error_response(e)

    async def _handle_login(self, request: Request) -> JSONResponse:
        """Handle user login."""
        try:
            body = await request.json()

            # Extract password
            password = body.pop("password", None)
            if not password:
                raise ValidationError("Password is required")

            # Authenticate
            user = await self.user_model.authenticate(password=password, **body)
            if user is None:
                raise UnauthorizedError("Invalid credentials")

            # Generate tokens
            user_id = str(user.id)
            access_token = self.jwt_manager.create_access_token(
                user_id,
                {"roles": user.roles or []},
            )
            refresh_token = self.jwt_manager.create_refresh_token(user_id)

            # Return user and tokens
            user_data = user.model_dump(
                exclude={"password_hash", "password_reset_token", "email_verification_token"}
            )

            return JSONResponse({
                "user": user_data,
                "access_token": access_token,
                "refresh_token": refresh_token,
                "token_type": "bearer",
            })

        except Exception as e:
            return self._error_response(e)

    async def _handle_refresh(self, request: Request) -> JSONResponse:
        """Handle token refresh."""
        try:
            body = await request.json()
            refresh_token = body.get("refresh_token")

            if not refresh_token:
                raise ValidationError("Refresh token is required")

            # Refresh tokens
            access_token, new_refresh_token = self.jwt_manager.refresh_access_token(
                refresh_token
            )

            return JSONResponse({
                "access_token": access_token,
                "refresh_token": new_refresh_token,
                "token_type": "bearer",
            })

        except Exception as e:
            return self._error_response(e)

    async def _handle_logout(self, request: Request) -> JSONResponse:
        """Handle user logout."""
        # In stateless JWT, logout is handled client-side
        # Optionally, we could maintain a token blacklist
        return JSONResponse({"message": "Logged out successfully"})

    async def _handle_me(self, request: Request) -> JSONResponse:
        """Get current user."""
        try:
            user = getattr(request.state, "user", None) if hasattr(request, "state") else None

            if user is None:
                raise UnauthorizedError("Not authenticated")

            user_data = user.model_dump(
                exclude={"password_hash", "password_reset_token", "email_verification_token"}
            )

            return JSONResponse(user_data)

        except Exception as e:
            return self._error_response(e)

    async def _handle_change_password(self, request: Request) -> JSONResponse:
        """Handle password change."""
        try:
            user = getattr(request.state, "user", None) if hasattr(request, "state") else None

            if user is None:
                raise UnauthorizedError("Not authenticated")

            body = await request.json()
            current_password = body.get("current_password")
            new_password = body.get("new_password")

            if not current_password or not new_password:
                raise ValidationError("Current password and new password are required")

            # Verify current password
            if not user.verify_password(current_password):
                raise UnauthorizedError("Current password is incorrect")

            # Set new password
            user.set_password(new_password)
            await user.save()

            return JSONResponse({"message": "Password changed successfully"})

        except Exception as e:
            return self._error_response(e)

    async def _handle_request_password_reset(self, request: Request) -> JSONResponse:
        """Handle password reset request."""
        try:
            body = await request.json()
            email = body.get("email")

            if not email:
                raise ValidationError("Email is required")

            # Find user
            user = await self.user_model.find_one(email=email)

            # Don't reveal whether email exists
            if user:
                token = user.generate_password_reset_token()
                await user.save()

                # TODO: Send email with reset link
                # For now, return token in development mode
                if self.config.debug:
                    return JSONResponse({
                        "message": "Password reset email sent",
                        "debug_token": token,
                    })

            return JSONResponse({"message": "If the email exists, a reset link has been sent"})

        except Exception as e:
            return self._error_response(e)

    async def _handle_reset_password(self, request: Request) -> JSONResponse:
        """Handle password reset with token."""
        try:
            body = await request.json()
            token = body.get("token")
            new_password = body.get("new_password")

            if not token or not new_password:
                raise ValidationError("Token and new password are required")

            # Find user with this token
            user = await self.user_model.find_one(password_reset_token=token)
            if not user:
                raise UnauthorizedError("Invalid or expired reset token")

            # Reset password
            success = await user.reset_password(token, new_password)
            if not success:
                raise UnauthorizedError("Invalid or expired reset token")

            return JSONResponse({"message": "Password reset successfully"})

        except Exception as e:
            return self._error_response(e)

    async def _handle_verify_email(self, request: Request) -> JSONResponse:
        """Handle email verification."""
        try:
            body = await request.json()
            token = body.get("token")

            if not token:
                raise ValidationError("Verification token is required")

            # Find user with this token
            user = await self.user_model.find_one(email_verification_token=token)
            if not user:
                raise UnauthorizedError("Invalid verification token")

            # Verify email
            success = await user.verify_email(token)
            if not success:
                raise UnauthorizedError("Invalid verification token")

            return JSONResponse({"message": "Email verified successfully"})

        except Exception as e:
            return self._error_response(e)

    async def _handle_resend_verification(self, request: Request) -> JSONResponse:
        """Handle resend verification email."""
        try:
            user = getattr(request.state, "user", None) if hasattr(request, "state") else None

            if user is None:
                raise UnauthorizedError("Not authenticated")

            if user.email_verified:
                return JSONResponse({"message": "Email already verified"})

            token = user.generate_email_verification_token()
            await user.save()

            # TODO: Send verification email
            if self.config.debug:
                return JSONResponse({
                    "message": "Verification email sent",
                    "debug_token": token,
                })

            return JSONResponse({"message": "Verification email sent"})

        except Exception as e:
            return self._error_response(e)

    def generate_routes(self, prefix: str = "/auth") -> list[Route]:
        """Generate authentication routes.

        Args:
            prefix: URL prefix for auth routes

        Returns:
            List of Starlette Route objects
        """
        return [
            Route(f"{prefix}/register", self._handle_register, methods=["POST"], name="auth_register"),
            Route(f"{prefix}/login", self._handle_login, methods=["POST"], name="auth_login"),
            Route(f"{prefix}/refresh", self._handle_refresh, methods=["POST"], name="auth_refresh"),
            Route(f"{prefix}/logout", self._handle_logout, methods=["POST"], name="auth_logout"),
            Route(f"{prefix}/me", self._handle_me, methods=["GET"], name="auth_me"),
            Route(f"{prefix}/change-password", self._handle_change_password, methods=["POST"], name="auth_change_password"),
            Route(f"{prefix}/password-reset-request", self._handle_request_password_reset, methods=["POST"], name="auth_password_reset_request"),
            Route(f"{prefix}/password-reset", self._handle_reset_password, methods=["POST"], name="auth_password_reset"),
            Route(f"{prefix}/verify-email", self._handle_verify_email, methods=["POST"], name="auth_verify_email"),
            Route(f"{prefix}/resend-verification", self._handle_resend_verification, methods=["POST"], name="auth_resend_verification"),
        ]
