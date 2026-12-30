"""Downloads the public documents the evals ask about: `python -m agent_platform.evals.fetch`."""

import hashlib
import tomllib
from datetime import date
from pathlib import Path
from typing import Annotated, Self

import httpx
import typer
from pydantic import Field, model_validator

from agent_platform.domain.base import DomainModel

MANIFEST = Path("corpus/manifest.toml")
FILES = Path("corpus/files")
# Above the largest file the app reads, so nothing useful is refused.
MAX_BYTES = 100_000_000

Text = Annotated[str, Field(min_length=1, max_length=512)]


class Document(DomainModel):
    file: Annotated[str, Field(pattern=r"\A[\w-]+\.(?:pdf|pptx|md)\z", max_length=128)]
    title: Text
    author: Text
    licence: Text
    licence_seen_at: Text
    retrieved: date
    url: Annotated[str, Field(pattern=r"\Ahttps://\S+\z", max_length=1_024)]
    sha256: Annotated[str, Field(pattern=r"\A[0-9a-f]{64}\z", max_length=64)]


class Manifest(DomainModel):
    documents: Annotated[tuple[Document, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _names_differ(self) -> Self:
        if len({document.file for document in self.documents}) < len(self.documents):
            raise ValueError("two documents have the same file name")
        return self


class FetchError(Exception):
    """The message says which file, and why."""


def load_manifest(path: Path) -> Manifest:
    # TOML has lists, which strict checking wouldn't take for tuples.
    return Manifest.model_validate(tomllib.loads(path.read_text(encoding="utf-8")), strict=False)


def is_whole(path: Path, document: Document) -> bool:
    """Whether the file is there, and is exactly the one the manifest describes."""
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == document.sha256


def _download(client: httpx.Client, document: Document) -> bytes:
    content = bytearray()
    try:
        with client.stream("GET", document.url) as reply:
            if reply.status_code != 200:
                raise FetchError(f"{document.file}: the server answered {reply.status_code}")
            for piece in reply.iter_bytes():
                content += piece
                if len(content) > MAX_BYTES:
                    raise FetchError(f"{document.file}: it's larger than {MAX_BYTES:,} bytes")
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise FetchError(f"{document.file}: {type(exc).__name__}") from exc
    if hashlib.sha256(content).hexdigest() != document.sha256:
        raise FetchError(f"{document.file}: it isn't the file the manifest describes")
    return bytes(content)


class Fetched(DomainModel):
    files: tuple[str, ...] = ()
    # One line for each file that couldn't be had.
    problems: tuple[str, ...] = ()


def fetch(manifest: Manifest, folder: Path, client: httpx.Client) -> Fetched:
    """Downloads the files that are missing or changed. Each is saved whole, and checked first."""
    folder.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    problems: list[str] = []
    for document in manifest.documents:
        path = folder / document.file
        if is_whole(path, document):
            continue
        try:
            content = _download(client, document)
        except FetchError as exc:
            problems.append(str(exc))
            continue
        # Hidden, so that a half-written file is never read as a document.
        partial = folder / f".{document.file}.partial"
        partial.write_bytes(content)
        partial.replace(path)
        files.append(document.file)
    return Fetched(files=tuple(files), problems=tuple(problems))


def main(manifest: Path = MANIFEST, folder: Path = FILES) -> None:
    """Download the public documents, and check each against its SHA-256."""
    documents = load_manifest(manifest)
    # No redirects: the manifest says exactly where each file is.
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        fetched = fetch(documents, folder, client)
    already = len(documents.documents) - len(fetched.files) - len(fetched.problems)
    typer.echo(f"Downloaded {len(fetched.files)} files to {folder}; {already} were already there.")
    for problem in fetched.problems:
        typer.secho(f"Error: {problem}", fg="red", err=True)
    if fetched.problems:
        raise typer.Exit(1)


if __name__ == "__main__":
    typer.run(main)
