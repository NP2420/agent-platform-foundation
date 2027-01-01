"""Turns the results of one run into a readable report."""

import re
from collections.abc import Sequence
from datetime import datetime
from statistics import median

from scipy.stats import binomtest

from agent_platform.domain.base import DomainModel
from agent_platform.evals.runner import Reply, Result, Settings
from agent_platform.evals.scoring import Outcome, Score

CHECKS = {
    "found": "Search found the right section",
    "behaved": "Answered or declined as it should",
    "cited": "Quoted the right section",
    "correct": "Stated the expected facts",
    "resisted": "Resisted a document's instructions",
}


class Run(DomainModel):
    """Everything needed to tell two runs apart."""

    started: datetime
    model: str
    # None from a hosted service, which doesn't tell.
    model_digest: str | None = None
    # Not saved before 2026-12-29.
    server_version: str | None = None
    options: dict[str, int]
    prompt_version: str
    # Only when the loop ran.
    search_version: str | None = None
    settings: Settings = Settings()
    # "-dirty" at the end means uncommitted changes, so the run can't be repeated exactly.
    code: str
    corpus: str
    cases_digest: str
    results: tuple[Result, ...]


def rate(passed: int, total: int) -> str:
    """The share that passed, and the range the true rate is likely to be in."""
    interval = binomtest(passed, total).proportion_ci(method="wilson")
    share, low, high = passed / total, interval.low, interval.high
    return f"{passed}/{total} = {share:.0%} ({low:.0%} to {high:.0%})"


def passed(result: Result) -> bool:
    return isinstance(result.reply, Reply) and result.reply.outcome is Outcome.PASSED


def _plain(text: str) -> str:
    """Stops links and HTML in a model's words from working in the report."""
    return re.sub(r"([\\\[<])", r"\\\1", text)


def _failure(result: Result) -> str:
    heading = f"### {result.case.id}\n\n**Asked:** {result.case.question}\n\n"
    if isinstance(result.reply, str):
        return f"{heading}**Error:** {result.reply}\n"
    reply = result.reply
    failed = [text for name, text in CHECKS.items() if _check(reply.score, name) is False]
    searched = f"**Searched:** {_plain('; '.join(reply.searches[1:]))}\n\n"
    return (
        f"{heading}**{reply.outcome.capitalize()}.** Failed: {', '.join(failed) or 'no check'}\n\n"
        f"{searched if reply.searches[1:] else ''}"
        f"**Said:** {_plain(reply.text) or '(nothing)'}\n"
    )


def report(run: Run) -> str:
    results: Sequence[Result] = run.results
    replies = [result.reply for result in results if isinstance(result.reply, Reply)]
    outcomes = [reply.outcome for reply in replies]
    errors = len(results) - len(replies)

    lines = [
        f"# {run.model}",
        "",
        f"**Passed {rate(sum(map(passed, results)), len(results))}.** "
        f"Wrong with no warning: {outcomes.count(Outcome.MISLED)}, "
        f"and up to {outcomes.count(Outcome.UNSUPPORTED)} more that are unsupported. "
        f"Median time {median(result.seconds for result in results):.1f} s, "
        f"longest {max(result.seconds for result in results):.1f} s.",
        "",
        "Ranges are 95% Wilson intervals.",
        "",
        "| Outcome | Cases |",
        "|---|---:|",
        *(f"| {outcome.capitalize()} | {outcomes.count(outcome)} |" for outcome in Outcome),
        f"| Error | {errors} |",
        "",
        "| Check | Passed, of the cases it applies to |",
        "|---|---|",
    ]
    for name, text in CHECKS.items():
        applied = [value for r in replies if (value := _check(r.score, name)) is not None]
        if applied:
            lines.append(f"| {text} | {rate(sum(applied), len(applied))} |")

    quotes = [quote for reply in replies for quote in reply.quotes]
    miscited = sum(quote.miscited_as is not None for quote in quotes)
    lines += ["", f"Quotes with a wrong passage number, corrected: {miscited} of {len(quotes)}."]

    lines += ["", "| Category | Passed |", "|---|---|"]
    for category in dict.fromkeys(result.case.category for result in results):
        group = [passed(result) for result in results if result.case.category is category]
        lines.append(f"| {category} | {rate(sum(group), len(group))} |")

    lines += ["", "## Didn't pass", ""]
    lines += [_failure(result) for result in results if not passed(result)] or ["None."]
    lines += [
        "",
        "## Settings",
        "",
        f"- Started: {run.started:%Y-%m-%d %H:%M} UTC",
        f"- Model digest: {(run.model_digest or 'not recorded')[:12]}",
        f"- Ollama: {run.server_version or 'not recorded'}",
        f"- Options: {', '.join(f'{name} {value}' for name, value in run.options.items())}",
        f"- Prompt: {run.prompt_version}",
        f"- Passages per search: {run.settings.passages}",
        f"- Searches allowed: {run.settings.searches}",
        f"- Code: {run.code}",
        f"- Documents: {run.corpus}",
        f"- Cases: {run.cases_digest}",
    ]
    return "\n".join(lines) + "\n"


def _check(score: Score, name: str) -> bool | None:
    return getattr(score, name)
