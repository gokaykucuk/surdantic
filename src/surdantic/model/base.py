"""Base Model class for Surdantic."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class ModelRegistry:
    """Registry for all Surdantic models."""

    def __init__(self) -> None:
        self._models: dict[str, type[Model]] = {}
        self._db: Any = None

    def register(self, model: type[Model]) -> None:
        """Register a model."""
        table_name = model._get_table_name()
        self._models[table_name] = model

    def get(self, table_name: str) -> type[Model] | None:
        """Get a model by table name."""
        return self._models.get(table_name)

    def all(self) -> dict[str, type[Model]]:
        """Get all registered models."""
        return self._models.copy()

    def set_db(self, db: Any) -> None:
        """Set the database client."""
        self._db = db

    def get_db(self) -> Any:
        """Get the database client."""
        return self._db


# Global model registry
_model_registry = ModelRegistry()


class ModelConfig:
    """Configuration for a Model."""

    table_name: str | None = None
    track_history: bool = False
    history_fields: list[str] | None = None
    history_exclude: list[str] | None = None
    history_limit: int = 0
    auto_version: bool = False
    soft_delete: bool = False
    indexes: list[dict[str, Any]] | None = None
    relations: dict[str, Any] | None = None
    url_prefix: str | None = None
    disabled_endpoints: list[str] | None = None
    endpoint_names: dict[str, str] | None = None


class Model(BaseModel):
    """Base model for Surdantic.

    All models inherit from this class and automatically get:
    - id: SurrealDB record ID
    - created_at: Timestamp when record was created
    - updated_at: Timestamp when record was last updated
    - owner: User ID who created/owns the record
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        extra="ignore",
    )

    # Auto-managed fields
    id: str | None = Field(default=None, description="SurrealDB record ID")
    created_at: datetime | None = Field(
        default=None, description="Timestamp when record was created"
    )
    updated_at: datetime | None = Field(
        default=None, description="Timestamp when record was last updated"
    )
    owner: str | None = Field(
        default=None, description="User ID who created/owns the record"
    )

    # Private attributes
    _original_data: dict[str, Any] = PrivateAttr(default_factory=dict)
    _is_new: bool = PrivateAttr(default=True)

    # Class-level configuration
    _config: ClassVar[ModelConfig] = ModelConfig()
    _permissions: ClassVar[dict[str, Any]] = {}
    _handlers: ClassVar[dict[str, Any]] = {}
    _hooks: ClassVar[dict[str, list[Any]]] = {}
    _input_filters: ClassVar[dict[str, Any]] = {}
    _output_filters: ClassVar[dict[str, Any]] = {}
    _sse_filters: ClassVar[list[Any]] = []

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Initialize subclass and register with the registry."""
        super().__init_subclass__(**kwargs)

        # Don't register the base Model class
        if cls.__name__ == "Model":
            return

        # Copy class variables to avoid sharing between subclasses
        cls._permissions = {}
        cls._handlers = {}
        cls._hooks = {
            "before_create": [],
            "after_create": [],
            "before_update": [],
            "after_update": [],
            "before_delete": [],
            "after_delete": [],
            "before_history": [],
            "after_history": [],
        }
        cls._input_filters = {}
        cls._output_filters = {}
        cls._sse_filters = []

        # Parse Config class if present
        if hasattr(cls, "Config"):
            config_class = getattr(cls, "Config")
            cls._config = ModelConfig()
            for attr in dir(config_class):
                if not attr.startswith("_") and hasattr(cls._config, attr):
                    setattr(cls._config, attr, getattr(config_class, attr))

        # Register the model
        _model_registry.register(cls)

    @classmethod
    def _get_table_name(cls) -> str:
        """Get the SurrealDB table name for this model."""
        if cls._config.table_name:
            return cls._config.table_name
        return cls.__name__.lower()

    @classmethod
    def _get_url_prefix(cls) -> str:
        """Get the URL prefix for this model's endpoints."""
        if cls._config.url_prefix:
            return cls._config.url_prefix
        return f"/{cls._get_table_name()}s"

    @classmethod
    def _from_db(cls, data: dict[str, Any]) -> Self:
        """Create instance from database record."""
        instance = cls.model_validate(data)
        instance._original_data = data.copy()
        instance._is_new = False
        return instance

    def _to_db(self) -> dict[str, Any]:
        """Convert instance to database record."""
        data = self.model_dump(exclude_none=True, exclude={"id"})
        return data

    def _get_changes(self) -> dict[str, Any]:
        """Get fields that have changed since loading."""
        if self._is_new:
            return self._to_db()

        changes = {}
        current_data = self._to_db()

        for key, value in current_data.items():
            original_value = self._original_data.get(key)
            if value != original_value:
                changes[key] = value

        return changes

    # ─────────────────────────────────────────────────────────────────
    # CRUD Class Methods
    # ─────────────────────────────────────────────────────────────────

    @classmethod
    async def get(
        cls,
        record_id: str,
        include: list[str] | None = None,
    ) -> Self | None:
        """Get a record by ID.

        Args:
            record_id: The record ID (can be just the ID part or full table:id)
            include: Optional list of relations to include

        Returns:
            Model instance or None if not found
        """
        from surdantic.db.query import Query

        # Normalize the record ID
        table = cls._get_table_name()
        if ":" not in record_id:
            record_id = f"{table}:{record_id}"

        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        query = Query(_model=cls).filter(id=record_id)
        if include:
            query = query.include(*include)

        return await query.first()

    @classmethod
    async def get_or_404(
        cls,
        record_id: str,
        include: list[str] | None = None,
    ) -> Self:
        """Get a record by ID or raise NotFoundError.

        Args:
            record_id: The record ID
            include: Optional list of relations to include

        Returns:
            Model instance

        Raises:
            NotFoundError: If record not found
        """
        from surdantic.exceptions import NotFoundError

        result = await cls.get(record_id, include=include)
        if result is None:
            raise NotFoundError(
                f"{cls.__name__} not found",
                resource_type=cls.__name__,
                resource_id=record_id,
            )
        return result

    @classmethod
    async def find(cls, **filters: Any) -> list[Self]:
        """Find records matching the filters.

        Args:
            **filters: Filter conditions

        Returns:
            List of matching model instances
        """
        from surdantic.db.query import Query

        return await Query(_model=cls).filter(**filters).all()

    @classmethod
    async def find_one(cls, **filters: Any) -> Self | None:
        """Find first record matching the filters.

        Args:
            **filters: Filter conditions

        Returns:
            Model instance or None
        """
        from surdantic.db.query import Query

        return await Query(_model=cls).filter(**filters).first()

    @classmethod
    async def count(cls, **filters: Any) -> int:
        """Count records matching the filters.

        Args:
            **filters: Filter conditions

        Returns:
            Number of matching records
        """
        from surdantic.db.query import Query

        return await Query(_model=cls).filter(**filters).count()

    @classmethod
    async def exists(cls, **filters: Any) -> bool:
        """Check if any records match the filters.

        Args:
            **filters: Filter conditions

        Returns:
            True if matching records exist
        """
        count = await cls.count(**filters)
        return count > 0

    @classmethod
    def query(cls) -> "Query[Self]":
        """Start a query builder for this model.

        Returns:
            Query builder instance
        """
        from surdantic.db.query import Query

        return Query(_model=cls)

    @classmethod
    async def create(cls, owner: str | None = None, **data: Any) -> Self:
        """Create a new record.

        Args:
            owner: Optional owner user ID
            **data: Record data

        Returns:
            Created model instance
        """
        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        # Set auto-managed fields
        now = datetime.now()
        data["created_at"] = now
        data["updated_at"] = now
        if owner:
            data["owner"] = owner

        # Run before_create hooks
        for hook in cls._hooks.get("before_create", []):
            data = await hook(data) if callable(hook) else data

        # Create in database
        table = cls._get_table_name()
        result = await db.create(table, data)

        # Create instance
        instance = cls._from_db(result)

        # Run after_create hooks
        for hook in cls._hooks.get("after_create", []):
            if callable(hook):
                await hook(instance)

        return instance

    @classmethod
    async def create_many(cls, records: list[dict[str, Any]], owner: str | None = None) -> list[Self]:
        """Create multiple records.

        Args:
            records: List of record data dictionaries
            owner: Optional owner user ID for all records

        Returns:
            List of created model instances
        """
        results = []
        for data in records:
            instance = await cls.create(owner=owner, **data)
            results.append(instance)
        return results

    @classmethod
    async def update_by_id(cls, record_id: str, **data: Any) -> Self | None:
        """Update a record by ID.

        Args:
            record_id: The record ID
            **data: Fields to update

        Returns:
            Updated model instance or None if not found
        """
        instance = await cls.get(record_id)
        if instance is None:
            return None

        for key, value in data.items():
            if hasattr(instance, key):
                setattr(instance, key, value)

        await instance.save()
        return instance

    @classmethod
    async def delete_by_id(cls, record_id: str) -> bool:
        """Delete a record by ID.

        Args:
            record_id: The record ID

        Returns:
            True if deleted, False if not found
        """
        instance = await cls.get(record_id)
        if instance is None:
            return False

        await instance.delete()
        return True

    @classmethod
    async def delete_many(cls, **filters: Any) -> int:
        """Delete records matching the filters.

        Args:
            **filters: Filter conditions

        Returns:
            Number of deleted records
        """
        from surdantic.db.query import Query

        return await Query(_model=cls).filter(**filters).delete()

    # ─────────────────────────────────────────────────────────────────
    # Instance Methods
    # ─────────────────────────────────────────────────────────────────

    async def save(self) -> Self:
        """Save the record to the database.

        Returns:
            Self for chaining
        """
        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        self.updated_at = datetime.now()

        if self._is_new:
            # Create new record
            if self.created_at is None:
                self.created_at = datetime.now()

            # Run before_create hooks
            data = self._to_db()
            for hook in self.__class__._hooks.get("before_create", []):
                if callable(hook):
                    data = await hook(data)

            table = self.__class__._get_table_name()
            result = await db.create(table, data)

            # Update instance with database values
            for key, value in result.items():
                if hasattr(self, key):
                    setattr(self, key, value)

            self._original_data = result.copy()
            self._is_new = False

            # Run after_create hooks
            for hook in self.__class__._hooks.get("after_create", []):
                if callable(hook):
                    await hook(self)
        else:
            # Update existing record
            changes = self._get_changes()
            if not changes:
                return self

            changes["updated_at"] = self.updated_at

            # Run before_update hooks
            for hook in self.__class__._hooks.get("before_update", []):
                if callable(hook):
                    changes = await hook(self, changes)

            # Track history if enabled
            if self.__class__._config.track_history:
                await self._save_history(changes)

            # Update in database
            result = await db.merge(self.id, changes)
            if result:
                self._original_data = result.copy()

            # Run after_update hooks
            for hook in self.__class__._hooks.get("after_update", []):
                if callable(hook):
                    await hook(self, changes)

        return self

    async def delete(self) -> None:
        """Delete the record from the database."""
        if self._is_new or not self.id:
            return

        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        # Run before_delete hooks
        for hook in self.__class__._hooks.get("before_delete", []):
            if callable(hook):
                await hook(self)

        # Soft delete if enabled
        if self.__class__._config.soft_delete:
            self.updated_at = datetime.now()
            await db.merge(self.id, {
                "deleted_at": datetime.now(),
                "updated_at": self.updated_at,
            })
        else:
            await db.delete(self.id)

        # Run after_delete hooks
        for hook in self.__class__._hooks.get("after_delete", []):
            if callable(hook):
                await hook(self)

    async def refresh(self) -> Self:
        """Refresh the record from the database.

        Returns:
            Self for chaining
        """
        if self._is_new or not self.id:
            return self

        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        result = await db.select(self.id)
        if result and isinstance(result, dict):
            for key, value in result.items():
                if hasattr(self, key):
                    setattr(self, key, value)
            self._original_data = result.copy()

        return self

    # ─────────────────────────────────────────────────────────────────
    # History Tracking
    # ─────────────────────────────────────────────────────────────────

    async def _save_history(self, changes: dict[str, Any]) -> None:
        """Save a history entry for changes."""
        db = _model_registry.get_db()
        if not db:
            return

        table = self.__class__._get_table_name()
        history_table = f"{table}_history"

        # Get current version
        version = getattr(self, "version", 1)
        if self.__class__._config.auto_version:
            version += 1
            changes["version"] = version

        history_data = {
            "record_id": self.id,
            "version": version,
            "changes": changes,
            "snapshot": self._original_data.copy(),
            "changed_at": datetime.now().isoformat(),
            "change_type": "update",
        }

        # Filter fields if configured
        if self.__class__._config.history_fields:
            history_data["changes"] = {
                k: v
                for k, v in changes.items()
                if k in self.__class__._config.history_fields
            }
        elif self.__class__._config.history_exclude:
            history_data["changes"] = {
                k: v
                for k, v in changes.items()
                if k not in self.__class__._config.history_exclude
            }

        # Run before_history hooks
        for hook in self.__class__._hooks.get("before_history", []):
            if callable(hook):
                history_data = await hook(self, history_data)

        await db.create(history_table, history_data)

        # Run after_history hooks
        for hook in self.__class__._hooks.get("after_history", []):
            if callable(hook):
                await hook(self, history_data)

    async def history(self, limit: int = 100) -> list[dict[str, Any]]:
        """Get the history of changes for this record.

        Args:
            limit: Maximum number of history entries to return

        Returns:
            List of history entries
        """
        if self._is_new or not self.id:
            return []

        db = _model_registry.get_db()
        if not db:
            return []

        table = self.__class__._get_table_name()
        history_table = f"{table}_history"

        sql = f"""
            SELECT * FROM {history_table}
            WHERE record_id = $record_id
            ORDER BY changed_at DESC
            LIMIT {limit}
        """

        results = await db.query(sql, {"record_id": self.id})
        return [r for r in results if isinstance(r, dict)]

    async def at_version(self, version: int) -> Self | None:
        """Get the record at a specific version.

        Args:
            version: The version number to retrieve

        Returns:
            Model instance at that version or None
        """
        if self._is_new or not self.id:
            return None

        db = _model_registry.get_db()
        if not db:
            return None

        table = self.__class__._get_table_name()
        history_table = f"{table}_history"

        sql = f"""
            SELECT snapshot FROM {history_table}
            WHERE record_id = $record_id AND version = $version
            LIMIT 1
        """

        results = await db.query(sql, {"record_id": self.id, "version": version})
        if results and isinstance(results[0], dict) and "snapshot" in results[0]:
            return self.__class__._from_db(results[0]["snapshot"])

        return None

    async def restore(self, version: int) -> Self:
        """Restore the record to a specific version.

        Args:
            version: The version number to restore to

        Returns:
            Self after restoration
        """
        old_version = await self.at_version(version)
        if old_version is None:
            from surdantic.exceptions import NotFoundError

            raise NotFoundError(f"Version {version} not found")

        # Copy data from old version
        old_data = old_version._to_db()
        for key, value in old_data.items():
            if key not in ("id", "created_at", "owner"):
                setattr(self, key, value)

        await self.save()
        return self

    # ─────────────────────────────────────────────────────────────────
    # Decorator Methods for Configuration
    # ─────────────────────────────────────────────────────────────────

    @classmethod
    def on_create(cls, func: Any) -> Any:
        """Decorator to register an after_create hook."""
        cls._hooks["after_create"].append(func)
        return func

    @classmethod
    def on_update(cls, func: Any) -> Any:
        """Decorator to register an after_update hook."""
        cls._hooks["after_update"].append(func)
        return func

    @classmethod
    def on_delete(cls, func: Any) -> Any:
        """Decorator to register an after_delete hook."""
        cls._hooks["after_delete"].append(func)
        return func

    @classmethod
    def before_create(cls, func: Any) -> Any:
        """Decorator to register a before_create hook."""
        cls._hooks["before_create"].append(func)
        return func

    @classmethod
    def before_update(cls, func: Any) -> Any:
        """Decorator to register a before_update hook."""
        cls._hooks["before_update"].append(func)
        return func

    @classmethod
    def before_delete(cls, func: Any) -> Any:
        """Decorator to register a before_delete hook."""
        cls._hooks["before_delete"].append(func)
        return func

    @classmethod
    def on_history(cls, func: Any) -> Any:
        """Decorator to register an after_history hook."""
        cls._hooks["after_history"].append(func)
        return func

    @classmethod
    def before_history(cls, func: Any) -> Any:
        """Decorator to register a before_history hook."""
        cls._hooks["before_history"].append(func)
        return func

    @classmethod
    def read(cls, func: Any) -> Any:
        """Decorator to set read permission."""
        cls._permissions["read"] = func
        return func

    @classmethod
    def create_permission(cls, func: Any) -> Any:
        """Decorator to set create permission."""
        cls._permissions["create"] = func
        return func

    @classmethod
    def update(cls, func: Any) -> Any:
        """Decorator to set update permission."""
        cls._permissions["update"] = func
        return func

    @classmethod
    def delete_permission(cls, func: Any) -> Any:
        """Decorator to set delete permission."""
        cls._permissions["delete"] = func
        return func

    @classmethod
    def write(cls, func: Any) -> Any:
        """Decorator to set write permission (create + update + delete)."""
        cls._permissions["create"] = func
        cls._permissions["update"] = func
        cls._permissions["delete"] = func
        return func

    @classmethod
    def handler(cls, action: str) -> Any:
        """Decorator to set a custom handler for an action."""

        def decorator(func: Any) -> Any:
            cls._handlers[action] = func
            return func

        return decorator

    @classmethod
    def input(cls, action: str) -> Any:
        """Decorator to set an input filter for an action."""

        def decorator(func: Any) -> Any:
            cls._input_filters[action] = func
            return func

        return decorator

    @classmethod
    def output(cls, action: str | None = None) -> Any:
        """Decorator to set an output filter."""

        def decorator(func: Any) -> Any:
            if action:
                cls._output_filters[action] = func
            else:
                cls._output_filters["default"] = func
            return func

        if callable(action):
            # Called as @Model.output without parentheses
            func = action
            cls._output_filters["default"] = func
            return func

        return decorator

    @classmethod
    def sse_filter(cls, func: Any) -> Any:
        """Decorator to add an SSE filter."""
        cls._sse_filters.append(func)
        return func

    @classmethod
    def endpoint(cls, method: str, path: str) -> Any:
        """Decorator to add a custom endpoint."""

        def decorator(func: Any) -> Any:
            # Store for later registration by the app
            if not hasattr(cls, "_custom_endpoints"):
                cls._custom_endpoints = []
            cls._custom_endpoints.append({
                "method": method.upper(),
                "path": path,
                "handler": func,
            })
            return func

        return decorator
