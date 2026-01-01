"""Tests for the query builder."""

import pytest
from surdantic.db.query import (
    FieldExpr,
    Condition,
    Operator,
    Query,
    asc,
    desc,
    and_,
    or_,
    SortExpr,
    SortOrder,
)
from surdantic import Model


class TestModel(Model):
    """Test model for query tests."""

    title: str
    count: int = 0
    published: bool = False


class TestFieldExpr:
    """Tests for FieldExpr."""

    def test_equality(self):
        """Test equality condition."""
        field = FieldExpr("title")
        cond = field == "hello"

        assert isinstance(cond, Condition)
        assert cond.field == "title"
        assert cond.operator == Operator.EQ
        assert cond.value == "hello"

    def test_inequality(self):
        """Test inequality condition."""
        field = FieldExpr("count")
        cond = field != 0

        assert cond.operator == Operator.NE
        assert cond.value == 0

    def test_greater_than(self):
        """Test greater than condition."""
        field = FieldExpr("count")
        cond = field > 10

        assert cond.operator == Operator.GT
        assert cond.value == 10

    def test_greater_equal(self):
        """Test greater or equal condition."""
        field = FieldExpr("count")
        cond = field >= 10

        assert cond.operator == Operator.GTE

    def test_less_than(self):
        """Test less than condition."""
        field = FieldExpr("count")
        cond = field < 10

        assert cond.operator == Operator.LT

    def test_less_equal(self):
        """Test less or equal condition."""
        field = FieldExpr("count")
        cond = field <= 10

        assert cond.operator == Operator.LTE

    def test_like(self):
        """Test LIKE condition."""
        field = FieldExpr("title")
        cond = field.like("%hello%")

        assert cond.operator == Operator.LIKE
        assert cond.value == "%hello%"

    def test_is_in(self):
        """Test IN condition."""
        field = FieldExpr("status")
        cond = field.is_in(["active", "pending"])

        assert cond.operator == Operator.IN
        assert cond.value == ["active", "pending"]

    def test_contains(self):
        """Test CONTAINS condition."""
        field = FieldExpr("tags")
        cond = field.contains("python")

        assert cond.operator == Operator.CONTAINS
        assert cond.value == "python"

    def test_is_null(self):
        """Test IS NULL condition."""
        field = FieldExpr("deleted_at")
        cond = field.is_null()

        assert cond.operator == Operator.IS_NULL

    def test_nested_field(self):
        """Test nested field access."""
        field = FieldExpr("author")
        nested = field.role

        assert isinstance(nested, FieldExpr)
        assert nested.name == "author.role"


class TestCondition:
    """Tests for Condition."""

    def test_to_surql(self):
        """Test converting condition to SurrealQL."""
        cond = Condition("title", Operator.EQ, "hello")
        sql, params = cond.to_surql(0)

        assert "title" in sql
        assert "=" in sql
        assert "p0" in sql
        assert params["p0"] == "hello"

    def test_negated_condition(self):
        """Test negated condition."""
        cond = Condition("published", Operator.EQ, True, negate=True)
        sql, params = cond.to_surql(0)

        assert "NOT" in sql


class TestSortExpr:
    """Tests for SortExpr."""

    def test_ascending(self):
        """Test ascending sort."""
        sort = asc(FieldExpr("created_at"))

        assert sort.order == SortOrder.ASC
        assert sort.to_surql() == "created_at ASC"

    def test_descending(self):
        """Test descending sort."""
        sort = desc(FieldExpr("created_at"))

        assert sort.order == SortOrder.DESC
        assert sort.to_surql() == "created_at DESC"

    def test_string_asc(self):
        """Test ascending with string."""
        sort = asc("title")
        assert sort.field == "title"


class TestQuery:
    """Tests for Query builder."""

    def test_basic_query(self):
        """Test basic query building."""
        query = Query(_model=TestModel)
        sql, params = query.build()

        assert "SELECT * FROM testmodel" in sql

    def test_where_condition(self):
        """Test query with WHERE condition."""
        field = FieldExpr("published")
        query = Query(_model=TestModel).where(field == True)
        sql, params = query.build()

        assert "WHERE" in sql
        assert "published" in sql

    def test_multiple_conditions(self):
        """Test query with multiple conditions."""
        query = Query(_model=TestModel)\
            .filter(published=True)\
            .filter(count__gte=10)
        sql, params = query.build()

        assert "AND" in sql

    def test_order_by(self):
        """Test ORDER BY clause."""
        query = Query(_model=TestModel).order_by("-created_at", "title")
        sql, params = query.build()

        assert "ORDER BY" in sql

    def test_limit_offset(self):
        """Test LIMIT and OFFSET."""
        query = Query(_model=TestModel).limit(10).offset(20)
        sql, params = query.build()

        assert "LIMIT 10" in sql
        assert "START 20" in sql

    def test_select_fields(self):
        """Test field selection."""
        query = Query(_model=TestModel).select("id", "title")
        sql, params = query.build()

        assert "SELECT id, title" in sql

    def test_include_relations(self):
        """Test FETCH for relations."""
        query = Query(_model=TestModel).include("author", "category")
        sql, params = query.build()

        assert "FETCH author, category" in sql

    def test_count_query(self):
        """Test count query building."""
        query = Query(_model=TestModel).filter(published=True)
        sql, params = query.build_count()

        assert "count()" in sql

    def test_filter_operators(self):
        """Test various filter operators."""
        query = Query(_model=TestModel).filter(
            title="hello",
            count__gt=5,
            count__lt=100,
            status__in=["active"],
        )
        sql, params = query.build()

        # All conditions should be present
        assert len(params) == 4


class TestLogicalCombinations:
    """Tests for AND/OR combinations."""

    def test_and_conditions(self):
        """Test AND combination."""
        cond = and_(
            Condition("published", Operator.EQ, True),
            Condition("count", Operator.GT, 10),
        )
        sql, params = cond.to_surql(0)

        assert "AND" in sql

    def test_or_conditions(self):
        """Test OR combination."""
        cond = or_(
            Condition("published", Operator.EQ, True),
            Condition("featured", Operator.EQ, True),
        )
        sql, params = cond.to_surql(0)

        assert "OR" in sql

    def test_nested_combinations(self):
        """Test nested AND/OR."""
        cond = and_(
            Condition("published", Operator.EQ, True),
            or_(
                Condition("featured", Operator.EQ, True),
                Condition("count", Operator.GT, 100),
            ),
        )
        sql, params = cond.to_surql(0)

        assert "AND" in sql
        assert "OR" in sql
