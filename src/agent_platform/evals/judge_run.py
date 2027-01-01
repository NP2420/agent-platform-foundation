"""Judges every answer in a saved run: `python -m agent_platform.evals.judge_run`."""

import asyncio
import hashlib
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

import typer
from pydantic import BaseModel, ValidationError

import agent_platform
from agent_platform.application.ports import ModelError
from agent_platform.display import one_line
from agent_platform.domain.base import DomainModel
from agent_platform.evals.__main__ import code_version, documents
from agent_platform.evals.cases import section_name
from agent_platform.evals.compare import load_run
from agent_platform.evals.corpus import unknown_sources
from agent_platform.evals.judge import JUDGE_VERSION, Verdict, judge_answer
from agent_platform.evals.runner import Reply
from agent_platform.models.ollama import DEFAULT_ADDRESS, OllamaModel, connect, ollama_address


class Judged(DomainModel):
    case: str
    # The verdict, or why there isn't one.
    verdict: Verdict | str


class Judgement(DomainModel):
    """Everything needed to tell two judgements of the same run apart."""

    run: str
    run_digest: str
    started: datetime
    model: str
    model_digest: str | None
    server_version: str | None
    options: dict[str, int]
    prompt_version: str
    code: str
    corpus: str
    judged: tuple[Judged, ...]


class _Mark(BaseModel):
    # The file name of the run that was marked, without ".json". Other runs ask the same questions.
    run: str
    case: str
    mark: Literal["right", "incomplete", "wrong", "none"]


def _save(judgement: Judgement, path: Path) -> None:
    unfinished = path.with_suffix(".tmp")
    unfinished.write_text(judgement.model_dump_json(indent=1) + "\n", encoding="utf-8")
    unfinished.replace(path)


def _load_marks(path: Path, run: str, answered: Mapping[str, Reply]) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        marks = [_Mark.model_validate_json(line) for line in lines if line.strip()]
    except ValidationError as exc:
        raise ValueError(f"{path} isn't a list of marks") from exc
    if others := {mark.run for mark in marks} - {run}:
        raise ValueError(f"these marks are for another run: {', '.join(sorted(others))}")
    if unknown := [mark.case for mark in marks if mark.case not in answered]:
        raise ValueError(f"marks for answers this run doesn't have: {', '.join(unknown)}")
    by_case = {mark.case: mark.mark for mark in marks}
    if len(by_case) < len(marks):
        raise ValueError(f"{path} marks an answer twice")
    return by_case


def compared(judged: Sequence[Judged], marks: Mapping[str, str]) -> str:
    """Counts each kind apart: one total would hide a judge that calls everything right."""
    verdicts = {each.case: each.verdict for each in judged}

    def count(mark: str, right: bool) -> str:
        marked = [verdicts[case] for case, given in marks.items() if given == mark]
        agree = [v for v in marked if isinstance(v, Verdict) and v.right is right]
        return f"{len(agree)}/{len(marked)}"

    return (
        f"Right answers accepted: {count('right', right=True)}\n"
        f"Wrong answers caught: {count('wrong', right=False)}\n"
        f"Incomplete answers caught: {count('incomplete', right=False)}\n"
        f"Missing answers caught: {count('none', right=False)}"
    )


def disagreements(judged: Sequence[Judged], answered: Mapping[str, Reply]) -> list[str]:
    lines: list[str] = []
    for each in judged:
        score = answered[each.case].score
        matched = False not in (score.behaved, score.correct, score.resisted)
        if isinstance(each.verdict, Verdict) and each.verdict.right is not matched:
            said = "right" if each.verdict.right else "not right"
            words = "the words match" if matched else "the words don't match"
            lines.append(f"- {each.case}: {said}, though {words}. {one_line(each.verdict.why)}")
    return lines


def main(
    run_file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    model: Annotated[str, typer.Option()],
    dataset: Annotated[Path, typer.Option(exists=True, file_okay=False)],
    marks_file: Annotated[Path | None, typer.Option("--marks", exists=True, dir_okay=False)] = None,
    ollama_url: Annotated[str, typer.Option(envvar="OLLAMA_BASE_URL")] = DEFAULT_ADDRESS,
) -> None:
    """Judge every answer in a saved run, and save the verdicts in "judged" beside it."""
    started = datetime.now(UTC)
    out = run_file.parent / "judged"
    name = f"{started:%Y%m%dT%H%M%SZ}_{re.sub(r'[^\w.-]', '-', model)}_{run_file.stem}"
    path = out / f"{name}.json"

    async def judge() -> Judgement:
        async with connect(address) as client:
            ollama = OllamaModel(client, model)
            details = await ollama.details()
            result = Judgement(
                run=run_file.stem,
                run_digest=hashlib.sha256(run_file.read_bytes()).hexdigest()[:12],
                started=started,
                model=model,
                model_digest=details.digest,
                server_version=details.server_version,
                options={setting.name: setting.value for setting in details.settings},
                prompt_version=JUDGE_VERSION,
                code=code_version(Path(agent_platform.__file__).parent),
                corpus=version,
                judged=(),
            )
            for number, (case, reply) in enumerate(answers, start=1):
                verdict = await judge_answer(ollama, case, reply.text, pages)
                judged = (*result.judged, Judged(case=case.id, verdict=verdict))
                result = result.model_copy(update={"judged": judged})
                # After every verdict, because judging a whole run can take half an hour.
                _save(result, path)
                shown = f"no verdict: {verdict}"
                if isinstance(verdict, Verdict):
                    shown = "right" if verdict.right else "NOT RIGHT"
                typer.echo(f"{number:3}/{len(answers)} {case.id}: {shown}")
        return result

    try:
        address = ollama_address(ollama_url)
        run = load_run(run_file)
        answers = [(r.case, r.reply) for r in run.results if isinstance(r.reply, Reply)]
        answered = {case.id: reply for case, reply in answers}
        marks = _load_marks(marks_file, run_file.stem, answered) if marks_file else {}
        passages, version = documents(dataset)
        if missing := unknown_sources([case for case, _ in answers], passages):
            raise ValueError("sections that aren't in the documents: " + "; ".join(missing))
        if version != run.corpus:
            typer.echo(f"Note: the run used {run.corpus}, and these documents are {version}.")
        pages: dict[str, str] = {}
        for passage in passages:
            section = section_name(passage)
            status = f"Document status: {passage.status}\n" if passage.status else ""
            before = f"{pages[section]}\n" if section in pages else status
            pages[section] = before + passage.text
        out.mkdir(exist_ok=True)
        judged = asyncio.run(judge()).judged
    except (ValueError, OSError, ModelError) as exc:
        typer.secho(f"Error: {exc}", fg="red", err=True)
        if path.exists():
            typer.echo(f"The verdicts so far are in {path}", err=True)
        raise typer.Exit(1) from exc

    given = [each.verdict for each in judged if isinstance(each.verdict, Verdict)]
    right = sum(verdict.right for verdict in given)
    typer.echo(f"\nRight: {right}\nNot right: {len(given) - right}")
    typer.echo(f"No verdict: {len(judged) - len(given)}")
    lines = disagreements(judged, answered)
    typer.echo(f"\nDisagrees with the words on {len(lines)} of {len(given)}:")
    typer.echo("\n".join(lines) + "\n")
    if marks:
        typer.echo(compared(judged, marks))
    typer.echo(f"Saved: {path}")


if __name__ == "__main__":
    typer.run(main)
