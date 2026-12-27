"""What the model proposes, and the answer a person sees after it is checked."""

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from agent_platform.domain.base import DomainModel
from agent_platform.domain.evidence import Quote, QuoteProblem
from agent_platform.domain.passages import Passage

AnswerText = Annotated[str, Field(max_length=8_000)]


class Draft(DomainModel):
    """The model's reply, before anything in it has been checked."""

    answered: bool
    text: AnswerText
    quotes: Annotated[tuple[Quote, ...], Field(max_length=20)]


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    DECLINED = "declined"
    # The model answered, but gave no quotes or at least one that failed the check.
    UNVERIFIED = "unverified"


class CheckedQuote(DomainModel):
    quote: Quote
    problem: QuoteProblem | None
    # The model's own passage number, if it was wrong and quote.passage has been corrected.
    miscited_as: int | None = None


class Answer(DomainModel):
    status: AnswerStatus
    text: AnswerText
    quotes: Annotated[tuple[CheckedQuote, ...], Field(max_length=20)]
    # In the order the model saw them, so quote.passage counts into this from 1.
    passages: Annotated[tuple[Passage, ...], Field(max_length=50)]
