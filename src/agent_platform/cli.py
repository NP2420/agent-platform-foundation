"""The `agent` command: reads arguments, runs the pipeline, prints the result."""

import asyncio
from pathlib import Path
from typing import Annotated

import httpx
import typer

from agent_platform.application.answering import answer_question
from agent_platform.application.ports import ModelError
from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.models.ollama import OllamaModel
from agent_platform.retrieval.markdown import load_markdown

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Answers questions about your documents, with quotes you can check."""


def _show(answer: Answer) -> None:
    if answer.status is AnswerStatus.DECLINED:
        typer.echo("The documents don't answer this.")
        if answer.text:
            typer.echo(answer.text)
        return

    if answer.status is AnswerStatus.UNVERIFIED:
        typer.secho(
            "UNVERIFIED: this answer isn't fully backed by quotes from the documents.",
            fg="yellow",
            bold=True,
        )
    typer.echo(answer.text)
    for checked in answer.quotes:
        number = checked.quote.passage
        if checked.problem is None:
            source = answer.passages[number - 1]
            typer.echo(f"\n  {source.file} > {source.heading}")
            if source.status:
                typer.echo(f"  Document status: {source.status}")
            typer.echo(f'  "{checked.quote.text}"')
        else:
            typer.echo(f'\n  {checked.problem} (passage {number})\n  "{checked.quote.text}"')


def _markdown_files(folder: Path) -> list[Path]:
    # Hidden folders such as .venv and .git hold other people's documents.
    return [
        file
        for file in folder.rglob("*.md")
        if not any(part.startswith(".") for part in file.relative_to(folder).parts)
    ]


@app.command()
def ask(
    question: str,
    docs: Annotated[
        Path, typer.Option(exists=True, file_okay=False, help="Folder of Markdown files.")
    ] = Path("docs"),
    model: Annotated[str, typer.Option(envvar="AGENT_MODEL")] = "qwen3:4b-q4_K_M",
    ollama_url: Annotated[str, typer.Option(envvar="OLLAMA_BASE_URL")] = "http://127.0.0.1:11434",
) -> None:
    """Answer one question from the documents in a folder."""

    async def run() -> Answer:
        passages = load_markdown(docs, _markdown_files(docs))
        # The first call also loads the model into memory. Proxy settings are ignored, so
        # documents only ever go to the address given.
        async with httpx.AsyncClient(base_url=ollama_url, timeout=180, trust_env=False) as client:
            return await answer_question(question, passages, OllamaModel(client, model))

    try:
        answer = asyncio.run(run())
    except ModelError as exc:
        typer.secho(f"Error: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    _show(answer)
