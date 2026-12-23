# ADR 0016: Pydantic for Domain Types

- **Status:** Accepted; amended 2026-11-28 (see the end)
- **Date:** 2026-11-26

## Context

M1.2 defines the core types: runs, steps, messages, tool calls, model results, events. The architecture said the domain imports no frameworks. The owner's goal is learning production AI engineering; dependencies are acceptable, and building something by hand is worthwhile only where it teaches something.

## Options considered

1. **Frozen dataclasses in the domain, Pydantic at the edges.** No dependency in the core, but hand-written validation, hand-written JSON conversion, and mapping code wherever objects cross the API or the database.
2. **Pydantic everywhere.** Validation, JSON, and JSON Schema built in; one shape from the API to storage.
3. **attrs.** Declarative validation, but a dependency without Pydantic's schema and JSON support, and less common in AI codebases.

## Decision

Pydantic v2 for domain types, configured strictly:

- `strict=True`: no silent type coercion (`"5"` stays an error).
- `extra="forbid"`: unknown fields are rejected.
- `frozen=True`: immutable; a state transition returns a new object.
- `pydantic>=2,<3`.

API request and response models stay separate from domain models wherever their shapes differ, so transport concerns don't leak into the domain.

## Why

- Pydantic is already in the dependency tree: the Anthropic SDK, the MCP SDK, and FastAPI all require it, so a dependency-free core would not remove it.
- The platform is schema-heavy: tool definitions are JSON Schema; tool calls, structured outputs, events, and API bodies are JSON in both directions.
- Validation runs whenever an object is built, including when it's rebuilt from storage or events.
- It is the standard in AI Python codebases, so the skill transfers.
- The learning in M1.2 is the state machine, which is the same with any of the three; hand-written validators would add boilerplate, not understanding.

## Consequences

- The architecture's dependency rule changes: the domain may import the standard library and Pydantic only.
- A Pydantic major-version upgrade would touch the domain. The version pin and strict tests contain that risk.

## Revisit when

A component needs zero dependencies, or profiling shows model construction on a hot path.

## Amendment, 2026-11-28

Agreed with the owner in the M1.2 design review. Where this section and the text above disagree, this section wins. Every rule was tested on Pydantic 2.14.4 before it was adopted; the results are in the evidence table at the end.

The four settings above stop the obvious mistakes but leave silent gaps: data that is invalid, mutable, or unbounded can still get in without an error. The rules below close them. Pydantic stays; the decision is not reopened.

### Configuration

Every domain model inherits one `DomainModel` base:

| Setting | Effect |
|---|---|
| `strict=True` | No type coercion |
| `frozen=True` | No attribute assignment |
| `extra="forbid"` | Unknown fields are errors |
| `revalidate_instances="always"` | A model instance passed into another model is checked again |
| `validate_default=True` | Default values are validated too |
| `allow_inf_nan=False` | No NaN or infinity, which break comparisons such as budget checks |

A subclass can override any of these, so a structural test checks the effective configuration of every concrete domain model, not only the base.

### Version

- **`pydantic>=2.14,<3`**, replacing `>=2,<3` above. 2.14 is the first release that supports Python 3.15 and `frozendict` (2.13.5 fails to build a schema for a `frozendict` field), and the version these rules were tested on. Python stays `>=3.15,<3.16` ([ADR 0014](0014-python-toolchain.md)).
- **The floor rises with the features we rely on,** in the same PR that starts relying on them. `uv.lock` selects the exact version; the floor records the oldest version the code is known to work with. The `dependency floors` CI job checks that the tests also pass at the declared floors: `uv sync --resolution lowest-direct`, then `uv run --no-sync pytest`.

### Types

- **Immutable all the way down.** Field types are `str`, `int`, `float`, `bool`, `None`, `UUID`, timezone-aware `datetime`, `StrEnum`, a `Literal` of `StrEnum` members (the tag of a discriminated union), other domain models, and `tuple`, `frozenset`, or `frozendict` of these. Prefer a tuple of small frozen models; use `frozendict` only for a genuine mapping. Never `list`, `dict`, `set`, `Any`, `object`, or non-frozen models. `frozen` is shallow, so the structural test checks field types recursively.
- **Datetimes:** naive values are rejected; aware values are normalised to UTC and serialised in UTC (`2026-11-28T00:00:00Z`).
- **Bounded:** every `str` field declares `max_length` and every collection a size limit. Large content goes into separate content records, referenced by ID.
- **Finite numbers:** every `float` field declares finite lower and upper bounds where the domain allows. An upper bound alone still admits negative infinity. For a naturally one-sided field, the test strategy explicitly excludes NaN and both infinities. `allow_inf_nan=False` stays on at runtime.
- **Enums:** `StrEnum` with every stored value written out (`QUEUED = "queued"`), never `auto()`. Member names may change; stored values may not. A snapshot test pins each enum's stored values.
- **No `@computed_field`.** A computed value appears in the dump and breaks the rebuild rule below. Derived values are functions.

### Building and changing objects

- **Transitions rebuild from plain data:** `model_dump()` (Python mode), apply the change, then `model_validate()`. This checks every level, whatever the configuration says.
- **Not allowed in the domain:** `model_construct()` and `model_copy()`, with or without `update=`. Both skip validation, and an unchanged copy of a frozen model has no use. An AST-based test fails if either appears.
- **Validation is never turned off for one field, and every data type is a `DomainModel`.** No `strict=False` on a field, no `SkipValidation`, `PlainValidator`, or `WrapValidator`, and no `BaseModel` (outside `base.py`), `RootModel`, `create_model`, dataclass, `NamedTuple`, or `TypedDict`: the structural tests find only `DomainModel` subclasses, so any other data type would go unchecked.
- **Nothing that changes the dump.** Domain models may not use `@field_serializer`, `@model_serializer`, `PlainSerializer` or `WrapSerializer`, `Field(exclude=...)` or `exclude_if`, `alias`, `validation_alias`, or `serialization_alias`, or `SecretStr` and `SecretBytes`. Each makes `model_dump()` return something the rebuild rejects or, worse, accepts with different values. Secrets are configuration, not domain data, and JSON storage would replace them with asterisks. The structural test reads Pydantic's own field and decorator records, including inherited decorators and `Annotated` metadata nested at any depth.
- **Round-trip property test.** For every concrete domain model, Hypothesis-generated valid instances must survive both `model_validate(model_dump())` and `model_validate_json(model_dump_json())`. The result is compared with a type-preserving equality, because plain `==` treats a `StrEnum` as equal to its string, a `frozendict` as equal to a `dict`, and `1` as equal to `1.0` and `True`. The generated cases cover every union variant and the important optional-field combinations. This catches what the ban list misses.
- **No trust in instances:** `model_validate(existing_instance)` returns the same object unchecked by default. `revalidate_instances="always"` covers instances nested in new models, and the rebuild rule covers transitions; neither relies on the other.

### Storage boundary

- **JSON only.** Persist with `model_dump_json()`; load with `model_validate_json()`. Never `json.loads()` followed by `model_validate()`, and never `model_dump(mode="json")` followed by validation: strict mode rejects the strings that JSON mode produces for UUIDs, datetimes, and enums.
- **Text from the database.** psycopg decodes JSON and JSONB columns into Python objects by default, which would reintroduce the Python-mode path. Storage adapters load JSON as text or bytes; a contract test in M2.1 asserts they never hand a dict to `model_validate_json()`.
- **Size in bytes.** Each event has a maximum UTF-8 serialised size, measured in bytes and enforced before persistence. One Japanese character is three bytes.
- **Schema evolution** of stored events is governed by the run history design, not by loosening these rules.

### Alternatives noted

msgspec, which is strict and fast, was not evaluated in the original ADR. It would not change the decision: Pydantic is already required by the Anthropic SDK, the MCP SDK, and FastAPI.

### Evidence

| Test (Pydantic 2.14.4, original four settings) | Result |
|---|---|
| `model_copy(update={"attempt": "not a number"})` | Accepted |
| Append to a `list` field of a frozen model | Mutated |
| `Run.model_validate(run)` on an invalid instance | Returned unchecked |
| Naive `datetime` in a `datetime` field | Accepted |
| `float("nan")` in a `float` field | Accepted |
| `@computed_field`, then rebuild from `model_dump()` | Rejected by `extra="forbid"` |
| Invalid default value | Accepted |
| Subclass with `frozen=False` | Mutated |
| 10 MB string | Accepted |
| `@field_serializer`, `@model_serializer`, `alias`, `serialization_alias`, then rebuild | Rebuild rejected |
| `PlainSerializer`, `Field(exclude=True)` with a default, then rebuild | **Silently different values** |
| `SecretStr` through JSON storage | Stored as `**********` |
| Hypothesis-generated instances with only `Ge(0)` or only `Le(...)` on a `float` | Generated infinity |
| `model_dump_json()` then `model_validate_json()` | Round trip correct under strict |
| Each fix above (`revalidate_instances`, `AwareDatetime` with UTC normalisation, `allow_inf_nan`, `validate_default`, `max_length`, tuples) | Rejected the bad input; valid input still worked |
