import subprocess
from pathlib import Path

import pytest

from agent_platform.evals.cases import Case, Category
from agent_platform.evals.corpus import Corpus, load_corpus, unknown_sources


def git(repo: Path, *arguments: str) -> str:
    who = ["-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    command = ["git", "-C", str(repo), *who, *arguments]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603


@pytest.fixture
def corpus(tmp_path: Path) -> Corpus:
    docs = tmp_path / "docs"
    (docs / "old").mkdir(parents=True)
    (docs / "pump.md").write_text("# Limits\nThe limit is 350 bar.\n", encoding="utf-8")
    (docs / "old" / "answers.md").write_text("# Answers\n350 bar.\n", encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "docs")
    return Corpus(
        commit=git(tmp_path, "rev-parse", "HEAD"), folder="docs", exclude=("old/answers.md",)
    )


def test_documents_are_read_as_they_were_at_the_commit(tmp_path: Path, corpus: Corpus) -> None:
    (tmp_path / "docs" / "pump.md").write_text("# Limits\nChanged.\n", encoding="utf-8")
    (tmp_path / "docs" / "new.md").write_text("# New\nAdded later.\n", encoding="utf-8")

    passages = load_corpus(corpus, tmp_path)

    assert [(p.file, p.heading, p.text) for p in passages] == [
        ("pump.md", "Limits", "The limit is 350 bar.")
    ]


def test_a_mistyped_excluded_file_is_rejected(tmp_path: Path, corpus: Corpus) -> None:
    mistyped = Corpus(commit=corpus.commit, folder="docs", exclude=("old/answer.md",))

    with pytest.raises(ValueError, match=r"aren't in the documents: old/answer\.md"):
        load_corpus(mistyped, tmp_path)


def test_a_document_that_cannot_be_read_is_rejected(tmp_path: Path, corpus: Corpus) -> None:
    (tmp_path / "docs" / "oil.md").write_bytes(b"\xff\xfe")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "damaged")
    damaged = Corpus(commit=git(tmp_path, "rev-parse", "HEAD"), folder="docs")

    with pytest.raises(ValueError, match=r"can't be read:\n  oil\.md: it isn't UTF-8 text"):
        load_corpus(damaged, tmp_path)


def test_a_mistyped_section_is_reported(tmp_path: Path, corpus: Corpus) -> None:
    case = Case(
        id="limit",
        category=Category.SINGLE_SOURCE,
        question="Q?",
        should_answer=True,
        facts=(("350 bar",),),
        sources=(("pump.md > Limits", "pump.md > Limit"),),
    )

    assert unknown_sources([case], load_corpus(corpus, tmp_path)) == ["limit: pump.md > Limit"]
