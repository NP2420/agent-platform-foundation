import math
import types
from collections.abc import Iterable
from datetime import datetime
from enum import IntEnum, StrEnum
from typing import Annotated, Any, Literal, NewType, get_args, get_origin
from uuid import UUID

import annotated_types as at
import pytest
from domain_models import domain_models
from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    PlainSerializer,
    SecretBytes,
    SecretStr,
    Strict,
    StringConstraints,
    WrapSerializer,
    computed_field,
    create_model,
    field_serializer,
    model_serializer,
)
from pydantic.fields import FieldInfo

import agent_platform.domain.ids as ids
from agent_platform.domain.base import DomainModel
from agent_platform.domain.types import UtcDatetime


def flatten(items: Iterable[object]) -> list[object]:
    flat: list[object] = []

    for item in items:
        if isinstance(item, FieldInfo):
            flat.extend(flatten(item.metadata))
        elif isinstance(item, at.GroupedMetadata):
            flat.extend(flatten(item))
        else:
            flat.append(item)

    return flat


def serializer_problems(items: list[object], where: str) -> list[str]:
    return [
        f"{where}: {type(item).__name__} is not allowed"
        for item in items
        if isinstance(item, (PlainSerializer, WrapSerializer))
    ]


def strictness_problems(items: list[object], where: str) -> list[str]:
    return [
        f"{where}: strict=False is not allowed"
        for item in items
        if isinstance(item, Strict) and not item.strict
    ]


def has(bounds: list[object], kind: type[object]) -> bool:
    return any(isinstance(bound, kind) for bound in bounds)


def size_problems(bounds: list[object], where: str, kind: str) -> list[str]:
    if has(bounds, at.MaxLen):
        return []
    return [f"{where}: {kind} needs a size limit (max_length)"]


def is_finite(value: object) -> bool:
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def float_problems(bounds: list[object], where: str) -> list[str]:
    lower_bounds: list[object] = []
    upper_bounds: list[object] = []

    for bound in bounds:
        if isinstance(bound, at.Ge):
            lower_bounds.append(bound.ge)
        elif isinstance(bound, at.Gt):
            lower_bounds.append(bound.gt)
        elif isinstance(bound, at.Le):
            upper_bounds.append(bound.le)
        elif isinstance(bound, at.Lt):
            upper_bounds.append(bound.lt)

    missing = [
        side
        for side, values in (
            ("lower", lower_bounds),
            ("upper", upper_bounds),
        )
        if not any(is_finite(value) for value in values)
    ]
    non_finite = any(not is_finite(value) for value in (*lower_bounds, *upper_bounds))

    if non_finite:
        return [f"{where}: float bounds must be finite"]
    if missing:
        return [f"{where}: float needs a finite {' and '.join(missing)} bound"]
    return []


def walk(tp: Any, bounds: list[object], where: str) -> list[str]:  # noqa: C901
    origin = get_origin(tp)
    args = get_args(tp)

    if origin is Annotated:
        added = flatten(args[1:])
        return (
            serializer_problems(added, where)
            + strictness_problems(added, where)
            + walk(args[0], bounds + added, where)
        )

    if isinstance(tp, NewType):
        return walk(tp.__supertype__, bounds, where)

    if origin is types.UnionType:
        return [
            problem
            for member in args
            if member is not type(None)
            for problem in walk(member, bounds, where)
        ]

    if tp is None or tp is type(None):
        return []

    # A discriminated union needs a Literal tag; enum members keep its stored value pinned.
    if origin is Literal and all(isinstance(member, StrEnum) for member in args):
        return []

    if origin is tuple:
        if not args:
            return [f"{where}: tuple must declare its element type"]
        if len(args) == 2 and args[1] is Ellipsis:
            return size_problems(bounds, where, "tuple") + walk(args[0], [], f"{where}[]")
        return [
            problem
            for index, member in enumerate(args)
            for problem in walk(member, [], f"{where}[{index}]")
        ]

    if origin is frozenset:
        if len(args) != 1:
            return [f"{where}: frozenset must declare exactly one element type"]
        return size_problems(bounds, where, "frozenset") + walk(args[0], [], f"{where}[]")

    if origin is frozendict:
        if len(args) != 2:
            return [f"{where}: frozendict must declare key and value types"]
        return (
            size_problems(bounds, where, "frozendict")
            + walk(args[0], [], f"{where}[key]")
            + walk(args[1], [], f"{where}[value]")
        )

    if tp is tuple:
        return [f"{where}: tuple must declare its element type"]
    if tp is frozenset:
        return [f"{where}: frozenset must declare its element type"]
    if tp is frozendict:
        return [f"{where}: frozendict must declare key and value types"]
    if tp is str:
        return [] if has(bounds, at.MaxLen) else [f"{where}: str needs a max_length"]
    if tp is float:
        return float_problems(bounds, where)
    if tp in (int, bool, UUID, AwareDatetime):
        return []
    if isinstance(tp, type) and issubclass(tp, (StrEnum, DomainModel)):
        return []

    return [f"{where}: type {tp!r} is not allowed"]


def type_violations(model: type[DomainModel]) -> list[str]:
    problems: list[str] = []

    for name, field in model.model_fields.items():
        metadata = flatten(field.metadata)
        problems.extend(serializer_problems(metadata, name))
        problems.extend(strictness_problems(metadata, name))
        problems.extend(walk(field.annotation, metadata, name))

        alias_features = {
            "alias": field.alias,
            "validation_alias": field.validation_alias,
            "serialization_alias": field.serialization_alias,
        }
        if field.alias is not None:
            problems.append(f"{name}: alias is not allowed")
        else:
            problems.extend(
                f"{name}: {feature} is not allowed"
                for feature in ("validation_alias", "serialization_alias")
                if alias_features[feature] is not None
            )

        if field.exclude is not None:
            problems.append(f"{name}: exclude is not allowed")
        if field.exclude_if is not None:
            problems.append(f"{name}: exclude_if is not allowed")

    decorators = model.__pydantic_decorators__
    for kind, found in (
        ("field serializer", decorators.field_serializers),
        ("model serializer", decorators.model_serializers),
        ("computed field", decorators.computed_fields),
    ):
        problems.extend(f"{name}: {kind} is not allowed" for name in found)

    return problems


def optional(annotation: Any) -> Any:
    return annotation | None


def model_with(annotation: Any) -> type[DomainModel]:
    return create_model("Case", __base__=DomainModel, value=(annotation, ...))


class Color(StrEnum):
    RED = "red"
    BLUE = "blue"


class Level(IntEnum):
    LOW = 1


class Inner(DomainModel):
    name: Annotated[str, Field(max_length=5)]


class Other(DomainModel):
    count: int


class TagRed(DomainModel):
    tag: Literal[Color.RED] = Color.RED


class TagBlue(DomainModel):
    tag: Literal[Color.BLUE] = Color.BLUE


class Plain(BaseModel):
    name: Annotated[str, Field(max_length=5)]


class WithFieldSerializer(DomainModel):
    value: Annotated[str, Field(max_length=5)]

    @field_serializer("value")
    def _value(self, value: str) -> str:
        return value


class WithModelSerializer(DomainModel):
    value: Annotated[str, Field(max_length=5)]

    @model_serializer
    def _model(self) -> dict[str, str]:
        return {"value": self.value}


class WithComputedField(DomainModel):
    value: Annotated[str, Field(max_length=5)]

    @computed_field
    @property
    def doubled(self) -> str:
        return self.value * 2


class InheritsSerializer(WithFieldSerializer):
    pass


class MaxLen:
    def __init__(self, max_length: int) -> None:
        self.max_length = max_length


Short = Annotated[str, Field(max_length=5)]
Unit = Annotated[float, Field(ge=0, le=1)]

GOOD: dict[str, Any] = {
    "int": int,
    "bool": bool,
    "uuid": UUID,
    "aware datetime": UtcDatetime,
    "StrEnum": Color,
    "Literal of StrEnum members": Literal[Color.RED],
    "discriminated union": Annotated[TagRed | TagBlue, Field(discriminator="tag")],
    "domain model": Inner,
    "str with Field bound": Short,
    "str with StringConstraints bound": Annotated[str, StringConstraints(max_length=5)],
    "str with annotated_types bound": Annotated[str, at.MaxLen(5)],
    "str with Len bound": Annotated[str, at.Len(0, 5)],
    "principal ID field": ids.PrincipalIdField,
    "UUID ID field": ids.RunIdField,
    "optional bounded str": optional(Short),
    "bound outside optional": Annotated[str | None, Field(max_length=5)],
    "union of models": Inner | Other,
    "bounded tuple of ints": Annotated[tuple[int, ...], Field(max_length=4)],
    "tuple of Field-bounded strs": Annotated[tuple[Short, ...], Field(max_length=4)],
    "tuple of MaxLen-bounded strs": Annotated[
        tuple[Annotated[str, at.MaxLen(5)], ...], at.MaxLen(4)
    ],
    "tuple of models": Annotated[tuple[Inner, ...], Field(max_length=4)],
    "fixed-shape tuple": tuple[int, bool],
    "bounded frozenset": Annotated[frozenset[int], Field(max_length=4)],
    "bounded frozendict": Annotated[frozendict[Short, int], Field(max_length=4)],
    "float with ge and le": Unit,
    "float with gt and lt": Annotated[float, Field(gt=0, lt=1)],
    "float with Interval": Annotated[float, at.Interval(ge=0, le=1)],
}

BAD: dict[str, tuple[Any, str]] = {
    "list": (list[int], "not allowed"),
    "dict": (dict[str, int], "not allowed"),
    "set": (set[int], "not allowed"),
    "Any": (Any, "not allowed"),
    "object": (object, "not allowed"),
    "datetime without timezone validation": (datetime, "datetime"),
    "Literal of strings": (Literal["a", "b"], "not allowed"),
    "Literal mixing enum and string": (Literal[Color.RED, "b"], "not allowed"),
    "strict turned off": (Annotated[int, Field(strict=False)], "strict=False"),
    "strict turned off inside tuple": (
        Annotated[tuple[Annotated[int, Strict(False)], ...], at.MaxLen(4)],
        "value[]: strict=False",
    ),
    "IntEnum": (Level, "Level"),
    "SecretStr": (SecretStr, "SecretStr"),
    "SecretBytes": (SecretBytes, "SecretBytes"),
    "model outside domain base": (Plain, "Plain"),
    "str with no bound": (str, "max_length"),
    "str with only a pattern": (Annotated[str, StringConstraints(pattern="a+")], "max_length"),
    "lookalike MaxLen metadata": (Annotated[str, MaxLen(5)], "max_length"),
    "optional str with no bound": (str | None, "max_length"),
    "union with disallowed member": (Inner | list[int], "not allowed"),
    "bare tuple": (tuple, "tuple must declare"),
    "tuple with no size limit": (tuple[int, ...], "size limit"),
    "fixed tuple reports bad position": (tuple[int, str], "value[1]: str needs"),
    "frozenset with no size limit": (frozenset[int], "size limit"),
    "frozendict with no size limit": (frozendict[Short, int], "size limit"),
    "tuple with unbounded strings": (
        Annotated[tuple[str, ...], Field(max_length=4)],
        "value[]: str needs",
    ),
    "tuple bounded only at its elements": (tuple[Short, ...], "size limit"),
    "frozenset of lists": (
        Annotated[frozenset[list[int]], Field(max_length=4)],
        "value[]: type",
    ),
    "frozendict with unbounded key": (
        Annotated[frozendict[str, int], Field(max_length=4)],
        "value[key]: str needs",
    ),
    "frozendict with list value": (
        Annotated[frozendict[Short, list[int]], Field(max_length=4)],
        "value[value]: type",
    ),
    "float with no bounds": (float, "lower and upper bound"),
    "float with only lower bound": (Annotated[float, Field(ge=0)], "upper bound"),
    "float with only upper bound": (Annotated[float, Field(le=1)], "lower bound"),
    "float with infinite upper bound": (
        Annotated[float, Field(ge=0, le=math.inf)],
        "bounds must be finite",
    ),
    "float with negative infinite lower bound": (
        Annotated[float, Field(ge=-math.inf, le=1)],
        "bounds must be finite",
    ),
    "float with only allow_inf_nan": (
        Annotated[float, Field(allow_inf_nan=False)],
        "lower and upper",
    ),
    "alias": (Annotated[str, Field(max_length=5, alias="v")], "alias is not allowed"),
    "validation_alias": (
        Annotated[str, Field(max_length=5, validation_alias="v")],
        "validation_alias is not allowed",
    ),
    "serialization_alias": (
        Annotated[str, Field(max_length=5, serialization_alias="v")],
        "serialization_alias is not allowed",
    ),
    "exclude": (Annotated[str, Field(max_length=5, exclude=True)], "exclude is not allowed"),
    "exclude_if": (
        Annotated[str, Field(max_length=5, exclude_if=lambda value: value == "")],
        "exclude_if is not allowed",
    ),
    "PlainSerializer": (
        Annotated[str, at.MaxLen(5), PlainSerializer(str)],
        "PlainSerializer",
    ),
    "WrapSerializer": (
        Annotated[str, at.MaxLen(5), WrapSerializer(lambda value, handler: handler(value))],
        "WrapSerializer",
    ),
    "PlainSerializer inside tuple": (
        Annotated[
            tuple[Annotated[str, at.MaxLen(5), PlainSerializer(str)], ...],
            at.MaxLen(4),
        ],
        "PlainSerializer",
    ),
    "WrapSerializer inside tuple": (
        Annotated[
            tuple[
                Annotated[
                    str,
                    at.MaxLen(5),
                    WrapSerializer(lambda value, handler: handler(value)),
                ],
                ...,
            ],
            at.MaxLen(4),
        ],
        "WrapSerializer",
    ),
}

BAD_MODELS: dict[str, tuple[type[DomainModel], str]] = {
    "field serializer": (WithFieldSerializer, "field serializer"),
    "model serializer": (WithModelSerializer, "model serializer"),
    "computed field": (WithComputedField, "computed field"),
    "inherited field serializer": (InheritsSerializer, "field serializer"),
}


@pytest.mark.parametrize("annotation", GOOD.values(), ids=GOOD.keys())
def test_allowed_field_types_pass(annotation: Any) -> None:
    assert type_violations(model_with(annotation)) == []


@pytest.mark.parametrize(("annotation", "fragment"), BAD.values(), ids=BAD.keys())
def test_disallowed_field_types_fail_for_the_stated_reason(
    annotation: Any,
    fragment: str,
) -> None:
    problems = type_violations(model_with(annotation))

    assert len(problems) == 1
    assert fragment in problems[0]


@pytest.mark.parametrize(("model", "fragment"), BAD_MODELS.values(), ids=BAD_MODELS.keys())
def test_banned_decorators_fail_for_the_stated_reason(
    model: type[DomainModel],
    fragment: str,
) -> None:
    problems = type_violations(model)

    assert len(problems) == 1
    assert fragment in problems[0]


def test_every_id_field_type_is_allowed() -> None:
    field_types = {
        name: value
        for name, value in vars(ids).items()
        if name.endswith("Field") and name != "Field"
    }

    assert len(field_types) == 9
    for name, field_type in field_types.items():
        assert type_violations(model_with(field_type)) == [], name


def test_all_domain_models_have_allowed_field_types() -> None:
    models = domain_models()

    assert DomainModel in models
    failures = {cls.__qualname__: type_violations(cls) for cls in models}
    assert {name: found for name, found in failures.items() if found} == {}
