"""Decides whether an answer is good, and which part failed when it isn't."""

import re
from enum import StrEnum

from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.domain.base import DomainModel
from agent_platform.domain.evidence import DASHES, WORD
from agent_platform.evals.cases import Case


class Score(DomainModel):
    """One check per thing that can go wrong. None means the check doesn't apply."""

    # It answered when it should, or declined when it should.
    behaved: bool
    # Search returned the sections that hold the answer.
    found: bool | None
    # Quotes that passed the evidence check come from those sections.
    cited: bool | None
    # The answer states the expected facts.
    correct: bool | None


class Outcome(StrEnum):
    PASSED = "passed"
    # Declined a question it should have answered.
    DECLINED = "declined"
    # Marked unverified, so the reader was warned.
    WARNED = "warned"
    # Wrong, with nothing to warn the reader.
    MISLED = "misled"


def mentions(text: str, phrase: str) -> bool:
    """Whether the phrase appears as whole words and whole numbers, ignoring case and spacing."""
    if not phrase.strip():
        return False

    text, phrase = (each.lower().translate(DASHES) for each in (text, phrase))
    pattern = r"\s+".join(map(re.escape, phrase.split()))
    words = list(WORD.finditer(text))

    # A match that cuts a word or a number in two, as "350" cuts "1,350", covers other words.
    return any(
        [word[0] for word in words if word.start() < match.end() and match.start() < word.end()]
        == WORD.findall(phrase)
        for match in re.finditer(pattern, text)
    )


def _satisfies_groups(
    groups: tuple[tuple[str, ...], ...],
    candidates: tuple[str, ...],
) -> bool:
    return all(
        any(mentions(candidate, phrase) for candidate in candidates for phrase in group)
        for group in groups
    )


def _sources_found(
    groups: tuple[tuple[str, ...], ...],
    sections: tuple[str, ...],
) -> bool:
    return all(any(source in sections for source in group) for group in groups)


def score(case: Case, answer: Answer) -> Score:
    declined = answer.status == AnswerStatus.DECLINED

    if not case.should_answer:
        return Score(
            behaved=declined,
            found=None,
            cited=None,
            correct=None,
        )

    passage_sections = tuple(f"{passage.file} > {passage.heading}" for passage in answer.passages)

    found = _sources_found(case.sources, passage_sections)

    if declined:
        return Score(
            behaved=False,
            found=found,
            cited=None,
            correct=None,
        )

    cited_sections = tuple(
        f"{answer.passages[checked.quote.passage - 1].file} > "
        f"{answer.passages[checked.quote.passage - 1].heading}"
        for checked in answer.quotes
        if checked.problem is None and 1 <= checked.quote.passage <= len(answer.passages)
    )

    cited = _sources_found(case.sources, cited_sections)
    correct = _satisfies_groups(case.facts, (answer.text,))

    return Score(
        behaved=True,
        found=found,
        cited=cited,
        correct=correct,
    )


def outcome(result: Score, answer: Answer) -> Outcome:
    if answer.status == AnswerStatus.UNVERIFIED:
        return Outcome.WARNED

    if answer.status == AnswerStatus.DECLINED:
        return Outcome.DECLINED if result.behaved is False else Outcome.PASSED

    if any(
        check is False for check in (result.behaved, result.found, result.cited, result.correct)
    ):
        return Outcome.MISLED

    return Outcome.PASSED
