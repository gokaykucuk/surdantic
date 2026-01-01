"""Tests for the base Model class."""

import pytest
from datetime import datetime
from pydantic import Field

from surdantic import Model
from surdantic.exceptions import NotFoundError


class TestModel(Model):
    """Test model for unit tests."""

    title: str
    content: str = ""
    count: int = 0
    published: bool = False


class TestModelWithHistory(Model):
    """Test model with history tracking."""

    name: str
    value: int = 0

    class Config:
        track_history = True


class TestModelUnit:
    """Unit tests for Model class (no database)."""

    def test_model_creation(self):
        """Test creating a model instance."""
        model = TestModel(title="Test", content="Hello")

        assert model.title == "Test"
        assert model.content == "Hello"
        assert model.count == 0
        assert model.published is False
        assert model.id is None
        assert model.created_at is None
        assert model.owner is None

    def test_model_validation(self):
        """Test Pydantic validation."""
        with pytest.raises(ValueError):
            TestModel()  # Missing required field

    def test_model_to_db(self):
        """Test converting model to database format."""
        model = TestModel(title="Test", content="Hello")
        data = model._to_db()

        assert "title" in data
        assert "content" in data
        assert "id" not in data  # id is excluded

    def test_model_from_db(self):
        """Test creating model from database record."""
        data = {
            "id": "testmodel:123",
            "title": "Test",
            "content": "Hello",
            "count": 5,
            "published": True,
            "created_at": "2024-01-01T00:00:00",
            "updated_at": "2024-01-01T00:00:00",
            "owner": "user:1",
        }

        model = TestModel._from_db(data)

        assert model.id == "testmodel:123"
        assert model.title == "Test"
        assert model._is_new is False

    def test_table_name(self):
        """Test automatic table name generation."""
        assert TestModel._get_table_name() == "testmodel"

    def test_url_prefix(self):
        """Test automatic URL prefix generation."""
        assert TestModel._get_url_prefix() == "/testmodels"

    def test_change_tracking(self):
        """Test change tracking for updates."""
        data = {
            "id": "testmodel:123",
            "title": "Original",
            "content": "Hello",
            "count": 0,
            "published": False,
            "created_at": "2024-01-01T00:00:00",
            "updated_at": "2024-01-01T00:00:00",
            "owner": None,
        }

        model = TestModel._from_db(data)
        model.title = "Updated"
        model.count = 5

        changes = model._get_changes()

        assert "title" in changes
        assert changes["title"] == "Updated"
        assert "count" in changes
        assert changes["count"] == 5
        assert "content" not in changes  # Unchanged


@pytest.mark.asyncio
class TestModelIntegration:
    """Integration tests for Model class (requires database)."""

    async def test_create_model(self, db):
        """Test creating a model in the database."""
        model = await TestModel.create(
            title="Test Post",
            content="This is a test",
            owner="user:1",
        )

        assert model.id is not None
        assert model.title == "Test Post"
        assert model.created_at is not None
        assert model.owner == "user:1"

    async def test_get_model(self, db):
        """Test getting a model by ID."""
        # Create
        created = await TestModel.create(
            title="Get Test",
            content="Content",
        )

        # Get
        model = await TestModel.get(created.id)

        assert model is not None
        assert model.id == created.id
        assert model.title == "Get Test"

    async def test_get_model_not_found(self, db):
        """Test getting a non-existent model."""
        model = await TestModel.get("testmodel:nonexistent")
        assert model is None

    async def test_get_or_404(self, db):
        """Test get_or_404 raises NotFoundError."""
        with pytest.raises(NotFoundError):
            await TestModel.get_or_404("testmodel:nonexistent")

    async def test_find_models(self, db):
        """Test finding models by criteria."""
        # Create test data
        await TestModel.create(title="Find 1", published=True)
        await TestModel.create(title="Find 2", published=True)
        await TestModel.create(title="Find 3", published=False)

        # Find published
        published = await TestModel.find(published=True)

        assert len(published) >= 2
        assert all(m.published for m in published)

    async def test_find_one(self, db):
        """Test finding a single model."""
        await TestModel.create(title="Unique Title", content="Unique")

        model = await TestModel.find_one(title="Unique Title")

        assert model is not None
        assert model.title == "Unique Title"

    async def test_count(self, db):
        """Test counting models."""
        # Create test data
        await TestModel.create(title="Count 1", published=True)
        await TestModel.create(title="Count 2", published=True)

        count = await TestModel.count(published=True)

        assert count >= 2

    async def test_exists(self, db):
        """Test checking existence."""
        await TestModel.create(title="Exists Test")

        assert await TestModel.exists(title="Exists Test")
        assert not await TestModel.exists(title="Does Not Exist")

    async def test_update_model(self, db):
        """Test updating a model."""
        model = await TestModel.create(title="Original")

        model.title = "Updated"
        model.count = 10
        await model.save()

        # Reload and verify
        reloaded = await TestModel.get(model.id)
        assert reloaded.title == "Updated"
        assert reloaded.count == 10

    async def test_delete_model(self, db):
        """Test deleting a model."""
        model = await TestModel.create(title="To Delete")
        model_id = model.id

        await model.delete()

        # Verify deleted
        deleted = await TestModel.get(model_id)
        assert deleted is None

    async def test_delete_by_id(self, db):
        """Test deleting by ID."""
        model = await TestModel.create(title="Delete by ID")

        result = await TestModel.delete_by_id(model.id)

        assert result is True
        assert await TestModel.get(model.id) is None

    async def test_query_builder(self, db):
        """Test the query builder."""
        # Create test data
        await TestModel.create(title="Query 1", count=10, published=True)
        await TestModel.create(title="Query 2", count=20, published=True)
        await TestModel.create(title="Query 3", count=30, published=False)

        # Query with filters
        results = await TestModel.query()\
            .filter(published=True)\
            .filter(count__gte=15)\
            .order_by("-count")\
            .all()

        assert len(results) >= 1
        assert all(r.published and r.count >= 15 for r in results)

    async def test_pagination(self, db):
        """Test pagination."""
        # Create test data
        for i in range(25):
            await TestModel.create(title=f"Page Test {i}")

        # Get first page
        page = await TestModel.query().paginate(page=1, per_page=10)

        assert len(page.items) == 10
        assert page.page == 1
        assert page.per_page == 10
        assert page.has_next is True
        assert page.pages >= 3

    async def test_hooks(self, db):
        """Test lifecycle hooks."""
        hook_called = {"before": False, "after": False}

        @TestModel.before_create
        async def before_hook(data):
            hook_called["before"] = True
            data["count"] = 999
            return data

        @TestModel.on_create
        async def after_hook(model, ctx=None):
            hook_called["after"] = True

        model = await TestModel.create(title="Hook Test")

        assert hook_called["before"] is True
        assert hook_called["after"] is True
        assert model.count == 999
