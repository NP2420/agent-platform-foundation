"""The documents a case set is asked about, frozen at one commit."""

import io
import subprocess
import tarfile
from collections.abc import Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from pydantic import Field

from agent_platform.adapters.documents import read_documents
from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import Case, section_name


class Corpus(DomainModel):
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    folder: str
    # Files that discuss the test questions, so they would give the answers away.
    exclude: tuple[str, ...] = ()


def read_all(folder: Path) -> list[Passage]:
    """Reads a folder the way the app does, but raises ValueError if a document can't be used.

    Scoring without it would blame the model for a file that nobody could read.
    """
    documents = read_documents(folder)
    if documents.skipped:
        problems = "\n  ".join(f"{skipped.file}: {skipped.why}" for skipped in documents.skipped)
        raise ValueError(f"documents that can't be read:\n  {problems}")
    return list(documents.passages)


def load_corpus(corpus: Corpus, repo: Path) -> list[Passage]:
    """Reads the files as they were at the commit, whatever the working copy says now.

    Raises ValueError if a document can't be used, or if an excluded file isn't there: a typo would
    let the answers back in.
    """
    command = ["git", "-C", str(repo), "archive", corpus.commit, "--", corpus.folder]
    archive = subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603
    with TemporaryDirectory() as folder, tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(folder, filter="data")
        passages = read_all(Path(folder, corpus.folder))
    if missing := set(corpus.exclude) - {passage.file for passage in passages}:
        names = ", ".join(sorted(missing))
        raise ValueError(f"excluded files that aren't in the documents: {names}")
    return [passage for passage in passages if passage.file not in corpus.exclude]


def unknown_sources(cases: Iterable[Case], passages: Sequence[Passage]) -> list[str]:
    """Expected sections that aren't in the documents: a typo would fail every model."""
    sections = {section_name(passage) for passage in passages}
    return [
        f"{case.id}: {source}"
        for case in cases
        for group in case.sources
        for source in group
        if source not in sections
    ]
