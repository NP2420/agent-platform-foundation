"""Typed identifiers and their validation (ADR 0016)."""

import re
from typing import Annotated, NewType
from uuid import UUID

from pydantic import BeforeValidator, StringConstraints
from pydantic.types import UuidVersion


class InvalidIdError(ValueError):
    """An ID that isn't in its one canonical form, or is the wrong UUID version."""


RunId = NewType("RunId", UUID)
StepId = NewType("StepId", UUID)
AttemptId = NewType("AttemptId", UUID)
InteractionId = NewType("InteractionId", UUID)
EventId = NewType("EventId", UUID)
ContentId = NewType("ContentId", UUID)
MessageId = NewType("MessageId", UUID)
ThreadId = NewType("ThreadId", UUID)

PrincipalId = NewType("PrincipalId", str)

# OpenID Connect allows any ASCII up to 255 characters; we also exclude spaces and
# control characters, so IDs are safe in logs and URLs.
_PRINCIPAL_ID_PATTERN = r"\A[!-~]{1,255}\z"


def _parse_canonical_uuid_str(value: str) -> UUID:
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise InvalidIdError("Invalid UUID") from exc

    if str(parsed) != value:
        raise InvalidIdError("UUID string must use canonical lowercase format")

    return parsed


def _parse_uuid(value: str | UUID) -> UUID:
    parsed = _parse_canonical_uuid_str(value) if isinstance(value, str) else value

    if parsed.version != 7:
        raise InvalidIdError("UUID must be version 7")

    return parsed


def _validate_uuid_field(value: object) -> object:
    # Reject non-canonical UUID strings before Pydantic normalizes them in JSON mode.
    if isinstance(value, str):
        _parse_canonical_uuid_str(value)
    return value


RunIdField = Annotated[RunId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]
StepIdField = Annotated[StepId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]
AttemptIdField = Annotated[AttemptId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]
InteractionIdField = Annotated[InteractionId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]
EventIdField = Annotated[EventId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]
ContentIdField = Annotated[ContentId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]
MessageIdField = Annotated[MessageId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]
ThreadIdField = Annotated[ThreadId, UuidVersion(7), BeforeValidator(_validate_uuid_field)]

PrincipalIdField = Annotated[
    PrincipalId, StringConstraints(pattern=_PRINCIPAL_ID_PATTERN, min_length=1, max_length=255)
]


def parse_run_id(value: str | UUID) -> RunId:
    return RunId(_parse_uuid(value))


def parse_step_id(value: str | UUID) -> StepId:
    return StepId(_parse_uuid(value))


def parse_attempt_id(value: str | UUID) -> AttemptId:
    return AttemptId(_parse_uuid(value))


def parse_interaction_id(value: str | UUID) -> InteractionId:
    return InteractionId(_parse_uuid(value))


def parse_event_id(value: str | UUID) -> EventId:
    return EventId(_parse_uuid(value))


def parse_content_id(value: str | UUID) -> ContentId:
    return ContentId(_parse_uuid(value))


def parse_message_id(value: str | UUID) -> MessageId:
    return MessageId(_parse_uuid(value))


def parse_thread_id(value: str | UUID) -> ThreadId:
    return ThreadId(_parse_uuid(value))


def parse_principal_id(value: str) -> PrincipalId:
    if re.fullmatch(_PRINCIPAL_ID_PATTERN, value) is None:
        raise InvalidIdError("Principal ID must be 1 to 255 printable ASCII characters, no spaces")

    return PrincipalId(value)
