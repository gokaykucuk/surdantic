"""Tests for the permission system."""

import pytest
from unittest.mock import MagicMock

from surdantic.auth.permissions import (
    Permission,
    PermissionResult,
    AllowAll,
    AllowNone,
    AllowAuthenticated,
    AllowPublished,
    OwnerOnly,
    HasRoles,
    allow,
    deny,
    roles,
    owner_only,
    check_permission,
)
from surdantic.api.context import RequestContext


class TestPermissionResult:
    """Tests for PermissionResult."""

    def test_bool_conversion(self):
        """Test boolean conversion."""
        assert bool(PermissionResult(True)) is True
        assert bool(PermissionResult(False)) is False

    def test_or_combination(self):
        """Test OR combination."""
        yes = PermissionResult(True)
        no = PermissionResult(False)

        assert bool(yes | no) is True
        assert bool(no | yes) is True
        assert bool(no | no) is False
        assert bool(yes | yes) is True

    def test_and_combination(self):
        """Test AND combination."""
        yes = PermissionResult(True)
        no = PermissionResult(False)

        assert bool(yes & yes) is True
        assert bool(yes & no) is False
        assert bool(no & yes) is False
        assert bool(no & no) is False

    def test_negation(self):
        """Test negation."""
        yes = PermissionResult(True)
        no = PermissionResult(False)

        assert bool(~yes) is False
        assert bool(~no) is True


class TestPermissions:
    """Tests for permission classes."""

    @pytest.fixture
    def mock_ctx(self):
        """Create a mock request context."""
        ctx = MagicMock(spec=RequestContext)
        ctx.user = None
        return ctx

    @pytest.fixture
    def authenticated_ctx(self):
        """Create an authenticated context."""
        ctx = MagicMock(spec=RequestContext)
        ctx.user = MagicMock()
        ctx.user.id = "user:123"
        ctx.user.roles = ["member"]
        return ctx

    @pytest.fixture
    def admin_ctx(self):
        """Create an admin context."""
        ctx = MagicMock(spec=RequestContext)
        ctx.user = MagicMock()
        ctx.user.id = "user:admin"
        ctx.user.roles = ["admin", "member"]
        return ctx

    def test_allow_all(self, mock_ctx):
        """Test AllowAll permission."""
        perm = AllowAll()
        assert bool(perm(mock_ctx)) is True

    def test_allow_none(self, mock_ctx):
        """Test AllowNone permission."""
        perm = AllowNone()
        assert bool(perm(mock_ctx)) is False

    def test_allow_authenticated(self, mock_ctx, authenticated_ctx):
        """Test AllowAuthenticated permission."""
        perm = AllowAuthenticated()

        assert bool(perm(mock_ctx)) is False  # Anonymous
        assert bool(perm(authenticated_ctx)) is True  # Authenticated

    def test_allow_published(self, authenticated_ctx):
        """Test AllowPublished permission."""
        perm = AllowPublished()

        published_record = MagicMock()
        published_record.published = True

        unpublished_record = MagicMock()
        unpublished_record.published = False

        assert bool(perm(authenticated_ctx, published_record)) is True
        assert bool(perm(authenticated_ctx, unpublished_record)) is False

    def test_owner_only(self, authenticated_ctx):
        """Test OwnerOnly permission."""
        perm = OwnerOnly()

        owned_record = MagicMock()
        owned_record.owner = "user:123"

        other_record = MagicMock()
        other_record.owner = "user:456"

        assert bool(perm(authenticated_ctx, owned_record)) is True
        assert bool(perm(authenticated_ctx, other_record)) is False

    def test_has_roles(self, authenticated_ctx, admin_ctx):
        """Test HasRoles permission."""
        admin_perm = HasRoles("admin")
        member_perm = HasRoles("member")
        both_perm = HasRoles("admin", "member", require_all=True)

        # Regular member
        assert bool(admin_perm(authenticated_ctx)) is False
        assert bool(member_perm(authenticated_ctx)) is True
        assert bool(both_perm(authenticated_ctx)) is False

        # Admin
        assert bool(admin_perm(admin_ctx)) is True
        assert bool(member_perm(admin_ctx)) is True
        assert bool(both_perm(admin_ctx)) is True


class TestPermissionCombination:
    """Tests for combining permissions."""

    @pytest.fixture
    def authenticated_ctx(self):
        ctx = MagicMock(spec=RequestContext)
        ctx.user = MagicMock()
        ctx.user.id = "user:123"
        ctx.user.roles = ["member"]
        return ctx

    def test_or_permission(self, authenticated_ctx):
        """Test OR combination of permissions."""
        perm = AllowNone() | AllowAuthenticated()

        # Should pass because authenticated
        assert bool(perm(authenticated_ctx)) is True

    def test_and_permission(self, authenticated_ctx):
        """Test AND combination of permissions."""
        owned_record = MagicMock()
        owned_record.owner = "user:123"

        perm = AllowAuthenticated() & OwnerOnly()

        assert bool(perm(authenticated_ctx, owned_record)) is True

    def test_not_permission(self, authenticated_ctx):
        """Test NOT permission."""
        perm = ~AllowNone()
        assert bool(perm(authenticated_ctx)) is True


class TestPresets:
    """Tests for permission presets."""

    def test_allow_presets(self):
        """Test allow presets."""
        assert isinstance(allow.all(), Permission)
        assert isinstance(allow.none(), Permission)
        assert isinstance(allow.authenticated(), Permission)
        assert isinstance(allow.verified(), Permission)
        assert isinstance(allow.published(), Permission)

    def test_roles_preset(self):
        """Test roles preset."""
        perm = roles("admin", "editor")
        assert isinstance(perm, Permission)

    def test_owner_only_preset(self):
        """Test owner_only preset."""
        perm = owner_only()
        assert isinstance(perm, Permission)


@pytest.mark.asyncio
class TestCheckPermission:
    """Tests for check_permission function."""

    async def test_check_permission_with_permission_instance(self):
        """Test checking a Permission instance."""
        ctx = MagicMock(spec=RequestContext)
        ctx.user = MagicMock()

        result = await check_permission(AllowAuthenticated(), ctx)
        assert bool(result) is True

    async def test_check_permission_with_callable(self):
        """Test checking a callable permission."""
        ctx = MagicMock(spec=RequestContext)
        ctx.user = MagicMock()

        def my_permission(ctx):
            return allow.authenticated()

        result = await check_permission(my_permission, ctx)
        assert bool(result) is True
