"""The documents a case set is asked about, which never change by themselves."""

import io
import subprocess
import tarfile
from collections.abc import Container, Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from pydantic import Field

from agent_platform.adapters.documents import read_documents
from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import Case, section_name
from agent_platform.evals.fetch import is_whole, load_manifest


class Corpus(DomainModel):
    """Files in this repository, as they were at one commit."""

    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    folder: str
    # Files that discuss the test questions, so they would give the answers away.
    exclude: tuple[str, ...] = ()


class PublicCorpus(DomainModel):
    """Files listed in a manifest, with their hashes, and downloaded by the fetch command."""

    manifest: str
    files: str


def read_all(folder: Path, listed: Container[str] | None = None) -> list[Passage]:
    """Reads a folder the way the app does, but raises ValueError if a document can't be used.

    Given a list of files, the others in the folder are ignored.

    Scoring without it would blame the model for a file that nobody could read. A page without text
    is let through, because unknown_sources names any case that needs one.
    """
    documents = read_documents(folder)
    skipped = [s for s in documents.skipped if listed is None or s.file in listed]
    if skipped:
        problems = "\n  ".join(f"{each.file}: {each.why}" for each in skipped)
        raise ValueError(f"documents that can't be read:\n  {problems}")
    return [p for p in documents.passages if listed is None or p.file in listed]


def load_corpus(corpus: Corpus, repo: Path) -> list[Passage]:
    """Reads the files as they were at the commit, whatever the working copy says now.

    Raises ValueError if the commit isn't here, if a document can't be used, or if an excluded file
    isn't there: a typo would let the answers back in.
    """
    command = ["git", "-C", str(repo), "archive", corpus.commit, "--", corpus.folder]
    try:
        archive = subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603
    except subprocess.CalledProcessError as exc:
        # A shallow clone holds only the newest commit.
        raise ValueError(
            f"can't read {corpus.folder} at {corpus.commit}. "
            f"If the commit is missing, run: git fetch --depth 1 origin {corpus.commit}"
        ) from exc
    with TemporaryDirectory() as folder, tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(folder, filter="data")
        passages = read_all(Path(folder, corpus.folder))
    if missing := set(corpus.exclude) - {passage.file for passage in passages}:
        names = ", ".join(sorted(missing))
        raise ValueError(f"excluded files that aren't in the documents: {names}")
    return [passage for passage in passages if passage.file not in corpus.exclude]


def load_public(corpus: PublicCorpus, repo: Path) -> list[Passage]:
    """Reads the files in the manifest. Raises ValueError if one is missing or changed."""
    if not (repo / corpus.manifest).is_file():
        raise ValueError(f"there is no manifest at {corpus.manifest}")
    manifest, folder = load_manifest(repo / corpus.manifest), repo / corpus.files
    wrong = [d.file for d in manifest.documents if not is_whole(folder / d.file, d)]
    if wrong:
        raise ValueError(
            f"documents that are missing or changed: {', '.join(wrong)}. "
            "Run: uv run python -m agent_platform.evals.fetch"
        )
    return read_all(folder, {document.file for document in manifest.documents})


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
