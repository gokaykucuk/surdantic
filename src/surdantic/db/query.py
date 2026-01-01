"""Query builder for Surdantic using Pydantic field traversal."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Generic, Self, TypeVar

if TYPE_CHECKING:
    from surdantic.model.base import Model

T = TypeVar("T", bound="Model")


class Operator(Enum):
    """SQL comparison operators."""

    EQ = "="
    NE = "!="
    GT = ">"
    GTE = ">="
    LT = "<"
    LTE = "<="
    LIKE = "~"
    ILIKE = "~"  # Case insensitive in SurrealDB
    IN = "IN"
    NOT_IN = "NOT IN"
    CONTAINS = "CONTAINS"
    CONTAINSALL = "CONTAINSALL"
    CONTAINSANY = "CONTAINSANY"
    CONTAINSNONE = "CONTAINSNONE"
    INSIDE = "INSIDE"
    IS_NULL = "IS NONE"
    IS_NOT_NULL = "IS NOT NONE"


class SortOrder(Enum):
    """Sort order."""

    ASC = "ASC"
    DESC = "DESC"


@dataclass
class Condition:
    """A query condition."""

    field: str
    operator: Operator
    value: Any
    negate: bool = False

    def to_surql(self, param_index: int) -> tuple[str, dict[str, Any]]:
        """Convert condition to SurrealQL.

        Args:
            param_index: Index for parameter naming

        Returns:
            Tuple of (condition string, parameters dict)
        """
        param_name = f"p{param_index}"

        if self.operator in (Operator.IS_NULL, Operator.IS_NOT_NULL):
            condition = f"{self.field} {self.operator.value}"
            return (f"NOT ({condition})" if self.negate else condition, {})

        if self.operator in (Operator.IN, Operator.NOT_IN):
            condition = f"{self.field} {self.operator.value} ${param_name}"
            return (
                f"NOT ({condition})" if self.negate else condition,
                {param_name: self.value},
            )

        condition = f"{self.field} {self.operator.value} ${param_name}"
        return (
            f"NOT ({condition})" if self.negate else condition,
            {param_name: self.value},
        )


@dataclass
class AndCondition:
    """Logical AND of conditions."""

    conditions: list[Condition | AndCondition | OrCondition]

    def to_surql(self, start_index: int) -> tuple[str, dict[str, Any]]:
        """Convert to SurrealQL."""
        parts = []
        params: dict[str, Any] = {}
        current_index = start_index

        for cond in self.conditions:
            sql, cond_params = cond.to_surql(current_index)
            parts.append(sql)
            params.update(cond_params)
            current_index += len(cond_params)

        return f"({' AND '.join(parts)})", params


@dataclass
class OrCondition:
    """Logical OR of conditions."""

    conditions: list[Condition | AndCondition | OrCondition]

    def to_surql(self, start_index: int) -> tuple[str, dict[str, Any]]:
        """Convert to SurrealQL."""
        parts = []
        params: dict[str, Any] = {}
        current_index = start_index

        for cond in self.conditions:
            sql, cond_params = cond.to_surql(current_index)
            parts.append(sql)
            params.update(cond_params)
            current_index += len(cond_params)

        return f"({' OR '.join(parts)})", params


@dataclass
class FieldExpr:
    """A field expression for building queries."""

    name: str

    def __eq__(self, other: Any) -> Condition:  # type: ignore[override]
        return Condition(self.name, Operator.EQ, other)

    def __ne__(self, other: Any) -> Condition:  # type: ignore[override]
        return Condition(self.name, Operator.NE, other)

    def __gt__(self, other: Any) -> Condition:
        return Condition(self.name, Operator.GT, other)

    def __ge__(self, other: Any) -> Condition:
        return Condition(self.name, Operator.GTE, other)

    def __lt__(self, other: Any) -> Condition:
        return Condition(self.name, Operator.LT, other)

    def __le__(self, other: Any) -> Condition:
        return Condition(self.name, Operator.LTE, other)

    def like(self, pattern: str) -> Condition:
        """SQL LIKE pattern matching."""
        return Condition(self.name, Operator.LIKE, pattern)

    def ilike(self, pattern: str) -> Condition:
        """Case-insensitive LIKE pattern matching."""
        return Condition(self.name, Operator.ILIKE, pattern)

    def is_in(self, values: list[Any]) -> Condition:
        """Check if value is in a list."""
        return Condition(self.name, Operator.IN, values)

    def not_in(self, values: list[Any]) -> Condition:
        """Check if value is not in a list."""
        return Condition(self.name, Operator.NOT_IN, values)

    def contains(self, value: Any) -> Condition:
        """Check if array contains value."""
        return Condition(self.name, Operator.CONTAINS, value)

    def contains_all(self, values: list[Any]) -> Condition:
        """Check if array contains all values."""
        return Condition(self.name, Operator.CONTAINSALL, values)

    def contains_any(self, values: list[Any]) -> Condition:
        """Check if array contains any of the values."""
        return Condition(self.name, Operator.CONTAINSANY, values)

    def is_null(self) -> Condition:
        """Check if field is null."""
        return Condition(self.name, Operator.IS_NULL, None)

    def is_not_null(self) -> Condition:
        """Check if field is not null."""
        return Condition(self.name, Operator.IS_NOT_NULL, None)

    def __getattr__(self, name: str) -> FieldExpr:
        """Support nested field access."""
        return FieldExpr(f"{self.name}.{name}")


@dataclass
class SortExpr:
    """A sort expression."""

    field: str
    order: SortOrder = SortOrder.ASC

    def to_surql(self) -> str:
        """Convert to SurrealQL."""
        return f"{self.field} {self.order.value}"


def asc(field_expr: FieldExpr | str) -> SortExpr:
    """Create ascending sort expression."""
    name = field_expr.name if isinstance(field_expr, FieldExpr) else field_expr
    return SortExpr(name, SortOrder.ASC)


def desc(field_expr: FieldExpr | str) -> SortExpr:
    """Create descending sort expression."""
    name = field_expr.name if isinstance(field_expr, FieldExpr) else field_expr
    return SortExpr(name, SortOrder.DESC)


def and_(*conditions: Condition | AndCondition | OrCondition) -> AndCondition:
    """Combine conditions with AND."""
    return AndCondition(list(conditions))


def or_(*conditions: Condition | AndCondition | OrCondition) -> OrCondition:
    """Combine conditions with OR."""
    return OrCondition(list(conditions))


@dataclass
class PaginatedResult(Generic[T]):
    """Paginated query result."""

    items: list[T]
    total: int
    page: int
    per_page: int

    @property
    def pages(self) -> int:
        """Total number of pages."""
        return (self.total + self.per_page - 1) // self.per_page

    @property
    def has_next(self) -> bool:
        """Whether there's a next page."""
        return self.page < self.pages

    @property
    def has_prev(self) -> bool:
        """Whether there's a previous page."""
        return self.page > 1


@dataclass
class Query(Generic[T]):
    """Query builder for a model."""

    _model: type[T]
    _conditions: list[Condition | AndCondition | OrCondition] = field(
        default_factory=list
    )
    _order_by: list[SortExpr] = field(default_factory=list)
    _limit: int | None = None
    _offset: int | None = None
    _includes: list[str] = field(default_factory=list)
    _fields: list[str] | None = None

    def where(
        self, condition: Condition | AndCondition | OrCondition | bool
    ) -> Self:
        """Add a WHERE condition."""
        if isinstance(condition, bool):
            # Support chaining with boolean results
            return self
        new_query = Query(
            _model=self._model,
            _conditions=self._conditions + [condition],
            _order_by=self._order_by.copy(),
            _limit=self._limit,
            _offset=self._offset,
            _includes=self._includes.copy(),
            _fields=self._fields.copy() if self._fields else None,
        )
        return new_query

    def filter(self, **kwargs: Any) -> Self:
        """Add filter conditions using kwargs.

        Supports operators as suffixes:
        - field=value: equality
        - field__ne=value: not equal
        - field__gt=value: greater than
        - field__gte=value: greater or equal
        - field__lt=value: less than
        - field__lte=value: less or equal
        - field__in=[values]: in list
        - field__contains=value: array contains
        """
        conditions: list[Condition] = []

        for key, value in kwargs.items():
            parts = key.split("__")
            field_name = parts[0]
            op = parts[1] if len(parts) > 1 else "eq"

            operator_map = {
                "eq": Operator.EQ,
                "ne": Operator.NE,
                "gt": Operator.GT,
                "gte": Operator.GTE,
                "lt": Operator.LT,
                "lte": Operator.LTE,
                "in": Operator.IN,
                "contains": Operator.CONTAINS,
                "like": Operator.LIKE,
                "ilike": Operator.ILIKE,
            }

            if op in operator_map:
                conditions.append(Condition(field_name, operator_map[op], value))
            else:
                # Unknown operator, treat as nested field
                field_name = key.replace("__", ".")
                conditions.append(Condition(field_name, Operator.EQ, value))

        new_query = self
        for cond in conditions:
            new_query = new_query.where(cond)
        return new_query

    def order_by(self, *exprs: SortExpr | str) -> Self:
        """Add ORDER BY clauses."""
        sort_exprs = []
        for expr in exprs:
            if isinstance(expr, str):
                if expr.startswith("-"):
                    sort_exprs.append(SortExpr(expr[1:], SortOrder.DESC))
                else:
                    sort_exprs.append(SortExpr(expr, SortOrder.ASC))
            else:
                sort_exprs.append(expr)

        new_query = Query(
            _model=self._model,
            _conditions=self._conditions.copy(),
            _order_by=self._order_by + sort_exprs,
            _limit=self._limit,
            _offset=self._offset,
            _includes=self._includes.copy(),
            _fields=self._fields.copy() if self._fields else None,
        )
        return new_query

    def limit(self, n: int) -> Self:
        """Set LIMIT."""
        new_query = Query(
            _model=self._model,
            _conditions=self._conditions.copy(),
            _order_by=self._order_by.copy(),
            _limit=n,
            _offset=self._offset,
            _includes=self._includes.copy(),
            _fields=self._fields.copy() if self._fields else None,
        )
        return new_query

    def offset(self, n: int) -> Self:
        """Set OFFSET."""
        new_query = Query(
            _model=self._model,
            _conditions=self._conditions.copy(),
            _order_by=self._order_by.copy(),
            _limit=self._limit,
            _offset=n,
            _includes=self._includes.copy(),
            _fields=self._fields.copy() if self._fields else None,
        )
        return new_query

    def include(self, *relations: str) -> Self:
        """Include related records (FETCH in SurrealQL)."""
        new_query = Query(
            _model=self._model,
            _conditions=self._conditions.copy(),
            _order_by=self._order_by.copy(),
            _limit=self._limit,
            _offset=self._offset,
            _includes=self._includes + list(relations),
            _fields=self._fields.copy() if self._fields else None,
        )
        return new_query

    def select(self, *fields: str) -> Self:
        """Select specific fields."""
        new_query = Query(
            _model=self._model,
            _conditions=self._conditions.copy(),
            _order_by=self._order_by.copy(),
            _limit=self._limit,
            _offset=self._offset,
            _includes=self._includes.copy(),
            _fields=list(fields),
        )
        return new_query

    def build(self) -> tuple[str, dict[str, Any]]:
        """Build the SurrealQL query.

        Returns:
            Tuple of (query string, parameters dict)
        """
        table = self._model._get_table_name()

        # SELECT clause
        if self._fields:
            select = ", ".join(self._fields)
        else:
            select = "*"

        sql = f"SELECT {select} FROM {table}"
        params: dict[str, Any] = {}
        param_index = 0

        # WHERE clause
        if self._conditions:
            where_parts = []
            for cond in self._conditions:
                cond_sql, cond_params = cond.to_surql(param_index)
                where_parts.append(cond_sql)
                params.update(cond_params)
                param_index += len(cond_params)
            sql += f" WHERE {' AND '.join(where_parts)}"

        # ORDER BY clause
        if self._order_by:
            order_parts = [expr.to_surql() for expr in self._order_by]
            sql += f" ORDER BY {', '.join(order_parts)}"

        # LIMIT and OFFSET
        if self._limit is not None:
            sql += f" LIMIT {self._limit}"
        if self._offset is not None:
            sql += f" START {self._offset}"

        # FETCH for includes
        if self._includes:
            sql += f" FETCH {', '.join(self._includes)}"

        return sql, params

    def build_count(self) -> tuple[str, dict[str, Any]]:
        """Build a COUNT query.

        Returns:
            Tuple of (query string, parameters dict)
        """
        table = self._model._get_table_name()
        sql = f"SELECT count() FROM {table} GROUP ALL"
        params: dict[str, Any] = {}
        param_index = 0

        if self._conditions:
            where_parts = []
            for cond in self._conditions:
                cond_sql, cond_params = cond.to_surql(param_index)
                where_parts.append(cond_sql)
                params.update(cond_params)
                param_index += len(cond_params)
            sql = f"SELECT count() FROM {table} WHERE {' AND '.join(where_parts)} GROUP ALL"

        return sql, params

    async def all(self) -> list[T]:
        """Execute query and return all results."""
        from surdantic.model.base import _model_registry

        sql, params = self.build()
        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        results = await db.query(sql, params)
        return [self._model._from_db(r) for r in results if isinstance(r, dict)]

    async def first(self) -> T | None:
        """Execute query and return first result."""
        limited = self.limit(1)
        results = await limited.all()
        return results[0] if results else None

    async def one(self) -> T:
        """Execute query and return exactly one result."""
        from surdantic.exceptions import NotFoundError

        result = await self.first()
        if result is None:
            raise NotFoundError(
                f"{self._model.__name__} not found",
                resource_type=self._model.__name__,
            )
        return result

    async def count(self) -> int:
        """Execute count query."""
        from surdantic.model.base import _model_registry

        sql, params = self.build_count()
        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        results = await db.query(sql, params)
        if results and isinstance(results[0], dict):
            return results[0].get("count", 0)
        return 0

    async def exists(self) -> bool:
        """Check if any records match the query."""
        count = await self.limit(1).count()
        return count > 0

    async def paginate(self, page: int = 1, per_page: int = 20) -> PaginatedResult[T]:
        """Execute query with pagination."""
        # Get total count
        total = await self.count()

        # Get paginated results
        offset = (page - 1) * per_page
        results = await self.limit(per_page).offset(offset).all()

        return PaginatedResult(
            items=results,
            total=total,
            page=page,
            per_page=per_page,
        )

    async def delete(self) -> int:
        """Delete all matching records.

        Returns:
            Number of deleted records
        """
        from surdantic.model.base import _model_registry

        table = self._model._get_table_name()
        params: dict[str, Any] = {}
        param_index = 0

        if self._conditions:
            where_parts = []
            for cond in self._conditions:
                cond_sql, cond_params = cond.to_surql(param_index)
                where_parts.append(cond_sql)
                params.update(cond_params)
                param_index += len(cond_params)
            sql = f"DELETE FROM {table} WHERE {' AND '.join(where_parts)}"
        else:
            sql = f"DELETE FROM {table}"

        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        results = await db.query(sql, params)
        if isinstance(results, list):
            return len(results)
        return 0

    async def update(self, **data: Any) -> list[T]:
        """Update all matching records.

        Args:
            **data: Fields to update

        Returns:
            Updated records
        """
        from surdantic.model.base import _model_registry

        table = self._model._get_table_name()
        params: dict[str, Any] = {}
        param_index = 0

        # Build SET clause
        set_parts = []
        for key, value in data.items():
            param_name = f"set_{key}"
            set_parts.append(f"{key} = ${param_name}")
            params[param_name] = value

        # Add updated_at
        params["set_updated_at"] = datetime.now().isoformat()
        set_parts.append("updated_at = $set_updated_at")

        sql = f"UPDATE {table} SET {', '.join(set_parts)}"

        if self._conditions:
            where_parts = []
            for cond in self._conditions:
                cond_sql, cond_params = cond.to_surql(param_index)
                where_parts.append(cond_sql)
                params.update(cond_params)
                param_index += len(cond_params)
            sql += f" WHERE {' AND '.join(where_parts)}"

        db = _model_registry.get_db()
        if not db:
            raise RuntimeError("Database not initialized")

        results = await db.query(sql, params)
        return [self._model._from_db(r) for r in results if isinstance(r, dict)]
