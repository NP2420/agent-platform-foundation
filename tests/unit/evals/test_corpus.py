import hashlib
import subprocess
from pathlib import Path

import pytest
from pdfs import make_pdf

from agent_platform.evals.cases import Case, Category, section_name
from agent_platform.evals.corpus import (
    Corpus,
    PublicCorpus,
    load_corpus,
    load_public,
    unknown_sources,
)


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


def test_a_commit_that_is_not_here_says_how_to_get_it(tmp_path: Path, corpus: Corpus) -> None:
    missing = corpus.model_copy(update={"commit": "0" * 40})

    with pytest.raises(ValueError, match=r"git fetch --depth 1 origin 0{40}"):
        load_corpus(missing, tmp_path)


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


@pytest.fixture
def public(tmp_path: Path) -> PublicCorpus:
    files = tmp_path / "files"
    files.mkdir()
    slides = make_pdf(["Momentum"])
    (files / "week3.pdf").write_bytes(slides)
    (files / "mine.md").write_text("# Mine\nNot in the manifest.\n")
    (files / "broken.pdf").write_bytes(b"not in it either")
    (tmp_path / "manifest.toml").write_text(
        '[[documents]]\nfile = "week3.pdf"\ntitle = "Week 3"\nauthor = "A. Lecturer"\n'
        'licence = "CC-BY-4.0"\nlicence_seen_at = "https://example.org"\nretrieved = 2026-12-29\n'
        f'url = "https://example.org/week3.pdf"\nsha256 = "{hashlib.sha256(slides).hexdigest()}"\n'
    )
    return PublicCorpus(manifest="manifest.toml", files="files")


def test_only_the_files_in_the_manifest_are_read(tmp_path: Path, public: PublicCorpus) -> None:
    assert [section_name(p) for p in load_public(public, tmp_path)] == ["week3.pdf > Page 1"]


@pytest.mark.parametrize("content", [None, b"edited"], ids=["missing", "changed"])
def test_a_missing_or_changed_file_says_how_to_get_it(
    tmp_path: Path, public: PublicCorpus, content: bytes | None
) -> None:
    file = tmp_path / "files" / "week3.pdf"
    file.unlink()
    if content is not None:
        file.write_bytes(content)

    with pytest.raises(ValueError, match=r"missing or changed: week3\.pdf\. Run: uv run .*fetch"):
        load_public(public, tmp_path)


def test_a_mistyped_manifest_is_named(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"there is no manifest at corpus/manifst\.toml"):
        load_public(PublicCorpus(manifest="corpus/manifst.toml", files="files"), tmp_path)
