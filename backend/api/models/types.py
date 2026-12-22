from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Any

from pgvector.sqlalchemy import VECTOR
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    model_validator,
)
from sqlalchemy import Dialect, Enum, Identity
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator
from sqlmodel import Field as Column
from sqlmodel import SQLModel

# Alembic needs the same constraint names in all databases.
SQLModel.metadata.naming_convention = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

EMBEDDING_DIMENSIONS = 4096

Text = Annotated[str, Field(min_length=1)]
ShortText = Annotated[Text, Field(max_length=200)]
TrimmedText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Fraction = Annotated[float, Field(ge=0, le=1)]


def check_stored_path(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("The path must stay in the storage folder.")
    return value


StoredPath = Annotated[Text, AfterValidator(check_stored_path)]


class Content(BaseModel):
    """A value in a JSON column. To change it, assign a new object to the column."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Box(Content):
    """A rectangle on a page. The origin is top left, and the page size is 1 by 1."""

    left: Fraction
    top: Fraction
    right: Fraction
    bottom: Fraction

    @model_validator(mode="after")
    def check_order(self) -> Box:
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("The box is empty.")
        return self


class ValidatedJSON(TypeDecorator[Any]):
    """A JSONB column that Pydantic validates on each write and read."""

    impl = JSONB(none_as_null=True)
    cache_ok = True

    def __init__(self, content_type: Any) -> None:
        super().__init__()
        self.content_type = content_type
        self._adapter = TypeAdapter(content_type)

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if value is None:
            return None
        return self._adapter.dump_python(
            self._adapter.validate_python(value), mode="json"
        )

    def process_result_value(self, value: Any, dialect: Dialect) -> Any:
        return None if value is None else self._adapter.validate_python(value)


def primary_key() -> Any:
    return Column(default=None, primary_key=True, sa_column_args=[Identity()])


def enum_type(values: type[StrEnum], name: str) -> Any:
    return Enum(
        values,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


def embedding() -> Any:
    return Column(default=None, sa_type=VECTOR(EMBEDDING_DIMENSIONS))
