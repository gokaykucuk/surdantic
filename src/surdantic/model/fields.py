"""Custom field types and relations for Surdantic models."""

from __future__ import annotations

from typing import Any

from pydantic import Field as PydanticField


def Field(  # noqa: N802
    default: Any = ...,
    *,
    unique: bool = False,
    index: bool = False,
    hidden: bool = False,
    readonly: bool = False,
    **kwargs: Any,
) -> Any:
    """Extended Field with Surdantic-specific options.

    Args:
        default: Default value
        unique: Whether the field must be unique
        index: Whether to create an index on this field
        hidden: Whether to hide the field from API responses by default
        readonly: Whether the field is read-only after creation
        **kwargs: Additional Pydantic Field arguments

    Returns:
        Pydantic Field with extra metadata
    """
    json_schema_extra = kwargs.pop("json_schema_extra", {}) or {}
    json_schema_extra.update({
        "surdantic_unique": unique,
        "surdantic_index": index,
        "surdantic_hidden": hidden,
        "surdantic_readonly": readonly,
    })

    return PydanticField(default, json_schema_extra=json_schema_extra, **kwargs)


class Relation:
    """Define a relation to another model.

    Examples:
        # Many-to-one
        author: str = Relation("User")

        # One-to-many (reverse)
        posts: list[str] = Relation("Post", reverse_field="author")

        # Many-to-many
        tags: list[str] = Relation("Tag", many=True)
    """

    def __init__(
        self,
        model: str,
        *,
        reverse_field: str | None = None,
        many: bool = False,
        cascade_delete: bool = False,
    ) -> None:
        """Initialize relation.

        Args:
            model: Name of the related model
            reverse_field: Field in related model that points back
            many: Whether this is a many-to-many relation
            cascade_delete: Whether to cascade deletes
        """
        self.model = model
        self.reverse_field = reverse_field
        self.many = many
        self.cascade_delete = cascade_delete

    def __repr__(self) -> str:
        return f"Relation({self.model!r})"
