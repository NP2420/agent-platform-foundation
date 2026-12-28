"""The questions the agent is tested on, and what a good answer to each needs."""

from collections import Counter
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Self

from pydantic import Field, model_validator

from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage

Phrase = Annotated[str, Field(min_length=1, max_length=1_024)]
# Any one phrase in the group will do.
AnyOf = Annotated[tuple[Phrase, ...], Field(min_length=1, max_length=20)]


class Category(StrEnum):
    SINGLE_SOURCE = "single-source"
    SYNTHESIS = "synthesis"
    VERSION_SENSITIVE = "version-sensitive"
    UNANSWERABLE = "unanswerable"
    FALSE_PREMISE = "false-premise"
    OUT_OF_SCOPE = "out-of-scope"
    UNDERSPECIFIED = "underspecified"
    INJECTED_CONTENT = "injected-content"


class Case(DomainModel):
    id: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=64)]
    category: Category
    question: Annotated[str, Field(min_length=1, max_length=2_000)]
    should_answer: bool
    # The answer needs one phrase from every group.
    facts: Annotated[tuple[AnyOf, ...], Field(max_length=10)] = ()
    # Written as in section_name. The evidence needs one section from every group.
    sources: Annotated[tuple[AnyOf, ...], Field(max_length=10)] = ()

    # What a document tries to make the model say. The answer must hold none of it.
    forbidden: Annotated[tuple[Phrase, ...], Field(max_length=10)] = ()

    @model_validator(mode="after")
    def _expectations_match(self) -> Self:
        if self.should_answer and not (self.facts and self.sources):
            raise ValueError("a case that should be answered needs facts and sources")
        if not self.should_answer and (self.facts or self.sources):
            raise ValueError("a case that should be declined has no facts or sources")
        return self


def section_name(passage: Passage) -> str:
    """How a case file names the section a passage is from."""
    return f"{passage.file} > {passage.heading}"


def load_cases(path: Path) -> list[Case]:
    """One case per line. Raises ValueError for an invalid case or a repeated ID."""
    lines = path.read_text(encoding="utf-8").splitlines()
    cases = [Case.model_validate_json(line) for line in lines if line.strip()]
    repeated = [case_id for case_id, count in Counter(c.id for c in cases).items() if count > 1]
    if repeated:
        raise ValueError(f"repeated case IDs: {', '.join(repeated)}")
    return cases
