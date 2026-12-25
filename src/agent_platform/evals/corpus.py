"""The documents a case set is asked about, frozen at one commit."""

import io
import subprocess
import tarfile
from collections.abc import Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from pydantic import Field

from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import Case
from agent_platform.retrieval.markdown import load_markdown


class Corpus(DomainModel):
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    folder: str
    # Files that discuss the test questions, so they would give the answers away.
    exclude: tuple[str, ...] = ()


def load_corpus(corpus: Corpus, repo: Path) -> list[Passage]:
    """Reads the files as they were at the commit, whatever the working copy says now.

    Raises ValueError if an excluded file isn't there: a typo would let the answers back in.
    """
    command = ["git", "-C", str(repo), "archive", corpus.commit, "--", corpus.folder]
    archive = subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603
    with TemporaryDirectory() as folder, tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(folder, filter="data")
        root = Path(folder, corpus.folder)
        files = set(root.rglob("*.md"))
        excluded = {root / name for name in corpus.exclude}
        if missing := excluded - files:
            names = ", ".join(sorted(file.relative_to(root).as_posix() for file in missing))
            raise ValueError(f"excluded files that aren't in the documents: {names}")
        return load_markdown(root, files - excluded)


def unknown_sources(cases: Iterable[Case], passages: Sequence[Passage]) -> list[str]:
    """Expected sections that aren't in the documents: a typo would fail every model."""
    sections = {f"{passage.file} > {passage.heading}" for passage in passages}
    return [
        f"{case.id}: {source}"
        for case in cases
        for group in case.sources
        for source in group
        if source not in sections
    ]
