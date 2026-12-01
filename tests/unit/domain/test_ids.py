import json
import uuid
from collections.abc import Callable
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from agent_platform.domain.base import DomainModel
from agent_platform.domain.ids import (
    AttemptIdField,
    ContentIdField,
    EventIdField,
    InteractionIdField,
    InvalidIdError,
    MessageIdField,
    PrincipalIdField,
    RunIdField,
    StepIdField,
    ThreadIdField,
    parse_attempt_id,
    parse_content_id,
    parse_event_id,
    parse_interaction_id,
    parse_message_id,
    parse_principal_id,
    parse_run_id,
    parse_step_id,
    parse_thread_id,
)

V7 = "01a2295f-8c80-7c5d-ae7f-8091a2b3c4d5"
V4 = "8c2b1f0e-3a4d-4e6f-9a1b-2c3d4e5f6a7b"

# Non-canonical representations that Python's UUID parser still accepts.
NON_CANONICAL = [
    V7.upper(),
    "{" + V7 + "}",
    "urn:uuid:" + V7,
    V7.replace("-", ""),
    " " + V7,
    V7 + " ",
]

BAD_PRINCIPALS = [
    "",
    "a" * 256,
    "a b",
    "a\tb",
    "é",
    "abc\n",
    "abc\r\n",
    "\x00",
    "\x7f",
]

EVERY_ALLOWED_CHARACTER = "".join(chr(code) for code in range(ord("!"), ord("~") + 1))


class AllIds(DomainModel):
    run_id: RunIdField
    step_id: StepIdField
    attempt_id: AttemptIdField
    interaction_id: InteractionIdField
    event_id: EventIdField
    content_id: ContentIdField
    message_id: MessageIdField
    thread_id: ThreadIdField
    owner: PrincipalIdField


# Each parser and field type is declared separately, so each one is tested.
UUID_FIELDS = [name for name in AllIds.model_fields if name != "owner"]
type Parser = Callable[[str | UUID], UUID]

UUID_PARSERS: list[Parser] = [
    parse_run_id,
    parse_step_id,
    parse_attempt_id,
    parse_interaction_id,
    parse_event_id,
    parse_content_id,
    parse_message_id,
    parse_thread_id,
]
for_each_uuid_parser = pytest.mark.parametrize(
    "parse",
    UUID_PARSERS,
    ids=lambda parse: parse.__name__,
)


def all_ids_json(**overrides: str) -> str:
    return json.dumps(dict.fromkeys(UUID_FIELDS, V7) | {"owner": "alice"} | overrides)


@for_each_uuid_parser
def test_canonical_v7_parses_as_a_string_and_as_a_uuid(parse: Parser) -> None:
    assert parse(V7) == UUID(V7)
    assert parse(UUID(V7)) == UUID(V7)


@for_each_uuid_parser
@pytest.mark.parametrize("text", NON_CANONICAL)
def test_non_canonical_spelling_is_rejected(parse: Parser, text: str) -> None:
    with pytest.raises(InvalidIdError):
        parse(text)


@for_each_uuid_parser
def test_v4_is_rejected_as_a_string_and_as_a_uuid(parse: Parser) -> None:
    with pytest.raises(InvalidIdError):
        parse(V4)
    with pytest.raises(InvalidIdError):
        parse(UUID(V4))


@for_each_uuid_parser
@pytest.mark.parametrize(
    "text", ["", "not-a-uuid", "x" * 36, "01a2295f-8c80-7c5d-ae7f-8091a2b3c4dz"]
)
def test_garbage_raises_our_error(parse: Parser, text: str) -> None:
    with pytest.raises(InvalidIdError):
        parse(text)


@for_each_uuid_parser
@given(st.builds(uuid.uuid7))
def test_any_uuid7_round_trips_through_its_string(parse: Parser, value: UUID) -> None:
    assert parse(str(value)) == value


def test_canonical_json_loads_and_dumps_unchanged() -> None:
    loaded = AllIds.model_validate_json(all_ids_json())
    assert json.loads(loaded.model_dump_json()) == json.loads(all_ids_json())


@pytest.mark.parametrize("field", UUID_FIELDS)
@pytest.mark.parametrize("text", [*NON_CANONICAL, V4])
def test_every_uuid_field_rejects_bad_json(field: str, text: str) -> None:
    with pytest.raises(ValidationError):
        AllIds.model_validate_json(all_ids_json(**{field: text}))


@pytest.mark.parametrize("field", UUID_FIELDS)
def test_python_code_must_pass_uuid_objects_not_strings(field: str) -> None:
    data: dict[str, object] = {name: UUID(V7) for name in UUID_FIELDS}
    data["owner"] = "alice"
    AllIds.model_validate(data)
    with pytest.raises(ValidationError):
        AllIds.model_validate(data | {field: V7})


@pytest.mark.parametrize("field", UUID_FIELDS)
def test_python_code_must_pass_v7_uuid_objects(field: str) -> None:
    data: dict[str, object] = {name: UUID(V7) for name in UUID_FIELDS}
    data["owner"] = "alice"

    with pytest.raises(ValidationError):
        AllIds.model_validate(data | {field: UUID(V4)})


@pytest.mark.parametrize("text", BAD_PRINCIPALS)
def test_bad_principal_is_rejected_by_the_parser(text: str) -> None:
    with pytest.raises(InvalidIdError):
        parse_principal_id(text)


@pytest.mark.parametrize("text", BAD_PRINCIPALS)
def test_bad_principal_is_rejected_by_the_field(text: str) -> None:
    with pytest.raises(ValidationError):
        AllIds.model_validate_json(all_ids_json(owner=text))


@pytest.mark.parametrize(
    "text",
    ["!" + "a" * 253 + "~", EVERY_ALLOWED_CHARACTER],
    ids=["255-characters", "every-allowed-character"],
)
def test_good_principal_is_accepted_by_the_parser_and_the_field(text: str) -> None:
    assert parse_principal_id(text) == text
    assert AllIds.model_validate_json(all_ids_json(owner=text)).owner == text
