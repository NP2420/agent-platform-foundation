"""How answers, saved runs, warnings and errors look in the terminal."""

import shutil
import sys
import textwrap
import unicodedata
from collections.abc import Sequence
from typing import NoReturn

import typer

from agent_platform.application.ports import RunContent
from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.domain.events import Event, ModelCompleted, ModelRequested
from agent_platform.domain.evidence import QuoteProblem
from agent_platform.domain.runs import (
    Active,
    Cancelled,
    ErrorFailure,
    Failed,
    FailureReason,
    Lifecycle,
)
from agent_platform.domain.timings import timings

_PROBLEMS = {
    QuoteProblem.NOT_FOUND: "these words aren't in this passage",
    QuoteProblem.UNKNOWN_PASSAGE: "there is no passage with this number",
    QuoteProblem.EMPTY: "the quote is empty",
}
_LIMITS = {
    FailureReason.DEADLINE_EXCEEDED: "It took longer than the time limit.",
    FailureReason.BUDGET_EXHAUSTED: "It used up its budget.",
}
_SETTINGS = {"num_ctx": "context", "num_predict": "answer limit", "max_tokens": "answer limit"}
_DIRECTION_MARKS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def _safe(text: str) -> str:
    """Removes control codes, which could move the cursor and hide the warning above."""
    return "".join(
        c
        for c in text
        if c == "\t"
        # Control codes, broken characters, and marks that reverse the reading direction.
        or (unicodedata.category(c) not in ("Cc", "Cs") and c not in _DIRECTION_MARKS)
    )


def one_line(text: str) -> str:
    """A name from a file, kept to one line so it can't pass for our own output."""
    return _safe(" ".join(text.split()))


def _heading(text: str) -> None:
    typer.secho(f"\n{text}", fg="cyan", bold=True)


def _indented(text: str, by: int, first: str = "") -> None:
    """Prints one line of text to the right of the margin, wrapped to fit the terminal."""
    # Unwrapped when the output goes to a file or another program.
    columns = shutil.get_terminal_size(fallback=(sys.maxsize, 0)).columns
    by = min(by, columns // 2)
    # Chinese letters and many symbols fill two columns, and textwrap counts one.
    wide = sum(unicodedata.east_asian_width(c) in "WF" for c in text)
    width = by + max(columns - by - wide, (columns - by) // 2)
    typer.echo(
        textwrap.fill(
            text,
            width=width,
            initial_indent=first.ljust(by),
            subsequent_indent=" " * by,
            # Keeps a path, an address, or an option such as --no-save whole.
            break_on_hyphens=False,
        )
    )


def _print_theirs(text: str) -> None:
    """Prints a model's or a person's own words.

    In a terminal only our headings start at the margin, so nothing in here can pass for one.
    """
    for line in text.splitlines():
        words = _safe(line).expandtabs()
        own_indent = len(words) - len(words.lstrip(" "))
        _indented(words.lstrip(" "), by=2 + own_indent)


def print_answer(answer: Answer) -> None:
    if answer.status is AnswerStatus.DECLINED:
        # Without quotes there is nothing to check, and a false document could be behind the words.
        said = answer.text.strip()
        typer.echo("No answer found. This isn't checked:" if said else "No answer found.")
        _print_theirs(answer.text)
        return

    if answer.status is AnswerStatus.UNVERIFIED:
        typer.secho(
            "UNVERIFIED: this answer isn't fully backed by quotes from the documents.",
            fg="yellow",
            bold=True,
        )
    _print_theirs(answer.text)
    if answer.quotes:
        _heading("QUOTES")
    for checked in answer.quotes:
        number = f"  [{checked.quote.passage}]"
        words = one_line(f'"{checked.quote.text}"')
        if checked.problem is None:
            source = answer.passages[checked.quote.passage - 1]
            _indented(one_line(f"{source.file} > {source.heading}"), by=6, first=number)
            _indented(words, by=6)
            if source.status:
                _indented(one_line(f"Document status: {source.status}"), by=6)
        else:
            _indented(f"NOT VERIFIED: {_PROBLEMS[checked.problem]}", by=6, first=number)
            _indented(words, by=6)


def print_run(events: Sequence[Event], state: Lifecycle, content: RunContent | None) -> None:
    answer = content.answer if content else None
    if content is None:
        typer.echo("The question and answer are no longer saved.")
    else:
        typer.secho("QUESTION", fg="cyan", bold=True)
        _print_theirs(content.question)
    if answer is not None:
        _heading("ANSWER")
        print_answer(answer)

    if isinstance(state, Active):
        _heading("NOT FINISHED")
        typer.echo("It's still running, was cut short, or couldn't be fully saved.")
    elif isinstance(state, Cancelled):
        _heading("CANCELLED")
        typer.echo("It was stopped before it finished.")
    elif isinstance(state, Failed):
        _heading("FAILED")
        failure = state.failure
        if isinstance(failure, ErrorFailure):
            typer.echo(one_line(failure.error.message))
        else:
            typer.echo(_LIMITS[failure.reason])

    if answer is not None and answer.passages:
        _heading("PASSAGES THE MODEL WAS GIVEN")
        quoted = {checked.quote.passage for checked in answer.quotes if checked.problem is None}
        for number, passage in enumerate(answer.passages, start=1):
            mark = " (quoted)" if number in quoted else ""
            _indented(
                one_line(f"{passage.file} > {passage.heading}{mark}"), by=6, first=f"  [{number}]"
            )
    _print_made_with(events)
    _print_times(events)

    # The computer's own time zone, which WSL can have set differently from Windows.
    asked_at = events[0].recorded_at.astimezone()
    typer.echo(f"\nRun {events[0].run_id}, {asked_at:%Y-%m-%d %H:%M %Z}")


def _print_made_with(events: Sequence[Event]) -> None:
    asked = next((event for event in events if isinstance(event, ModelRequested)), None)
    if asked is None:
        return
    _heading("MADE WITH")
    details = asked.details
    if details is None:
        model, version, settings = asked.model, "not recorded", "not recorded"
    else:
        model = f"{asked.model} ({details.digest[:12]})" if details.digest else asked.model
        version = details.server_version
        settings = ", ".join(f"{_SETTINGS.get(s.name, s.name)} {s.value}" for s in details.settings)
    for name, value in (
        ("model", model),
        ("Ollama", version),
        ("settings", settings),
        ("instructions", asked.prompt_version),
    ):
        # A hosted model doesn't run on Ollama.
        if value is not None:
            _indented(one_line(value), by=16, first=f"  {name}")


def _print_times(events: Sequence[Event]) -> None:
    took = timings(events)
    _heading("TIME")
    _print_time("search", took.search_ms)
    for event in events:
        if isinstance(event, ModelRequested) and took.model_ms is not None:
            _print_time("model", took.model_ms, one_line(event.model))
        if isinstance(event, ModelCompleted):
            _print_time("  loading it", event.load_ms)
            _print_time("  reading the prompt", event.prompt_ms, _tokens(event.prompt_tokens))
            _print_time("  writing the answer", event.answer_ms, _tokens(event.answer_tokens))
    _print_time("total", took.total_ms)


def _print_time(name: str, ms: int | None, note: str = "") -> None:
    # The model server may leave a time out.
    if ms is not None:
        typer.echo(f"  {name:<20}{ms / 1_000:6.1f} s   {note}".rstrip())


def _tokens(count: int | None) -> str:
    return "" if count is None else f"{count:,} tokens"


def warn(text: str) -> None:
    typer.secho(text, fg="yellow", err=True)


def fail(text: str) -> NoReturn:
    typer.secho(f"Error: {text}", fg="red", err=True)
    raise typer.Exit(1)
