import json
from collections.abc import Sequence
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner, Result

from agent_platform.application.ports import ModelError, ModelReply, NextSearch
from agent_platform.domain.answers import Draft
from agent_platform.domain.events import ModelDetails, Setting
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.evals import __main__ as command
from agent_platform.evals.corpus import Corpus, PublicCorpus
from agent_platform.evals.report import Run
from agent_platform.evals.runner import Reply, Settings
from agent_platform.models.ollama import OllamaModel
from agent_platform.models.prompt import SEARCH_VERSION

CASE: dict[str, object] = {
    "id": "limit",
    "category": "single-source",
    "question": "What is the limit?",
    "should_answer": True,
    "facts": [["350 bar"]],
    "sources": [["pump.md > Limits"]],
}


@pytest.fixture(autouse=True)
def fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    async def draft(self: OllamaModel, question: str, passages: Sequence[Passage]) -> ModelReply:
        quote = Quote(passage=1, text="limit is 350 bar")
        return ModelReply(draft=Draft(answered=True, text="350 bar.", quotes=(quote,)))

    async def next_search(
        self: OllamaModel, question: str, searches: Sequence[str], passages: Sequence[Passage]
    ) -> NextSearch:
        return NextSearch(query=None)

    async def details(self: OllamaModel) -> ModelDetails:
        return ModelDetails(
            digest="abc", server_version="0.40.18", settings=(Setting(name="seed", value=42),)
        )

    def load(corpus: Corpus, repo: Path) -> list[Passage]:
        text = "The limit is 350 bar."
        return [Passage(file="pump.md", heading="Limits", status=None, text=text)]

    def git(folder: Path, *arguments: str) -> str:
        return "somewhere"

    monkeypatch.setattr(OllamaModel, "draft", draft)
    monkeypatch.setattr(OllamaModel, "next_search", next_search)
    monkeypatch.setattr(OllamaModel, "details", details)
    monkeypatch.setattr(command, "load_corpus", load)
    monkeypatch.setattr(command, "_git", git)


def run(folder: Path, case: dict[str, object], *models: str, extra: Sequence[str] = ()) -> Result:
    corpus = {"commit": "0" * 40, "folder": "docs"}
    (folder / "corpus.json").write_text(json.dumps(corpus), encoding="utf-8")
    (folder / "cases.jsonl").write_text(json.dumps(case) + "\n", encoding="utf-8")
    app = typer.Typer()
    app.command()(command.main)
    options = [option for model in models for option in ("--model", model)]
    return CliRunner().invoke(
        app, ["--dataset", str(folder), "--out", str(folder / "out"), *options, *extra]
    )


def test_each_model_gets_a_report_and_its_raw_results(tmp_path: Path) -> None:
    result = run(tmp_path, CASE, "small:4b", "big:8b")

    assert result.exit_code == 0
    assert "small:4b: passed 1/1" in result.stdout
    assert "big:8b: passed 1/1" in result.stdout
    assert len(list((tmp_path / "out").glob("*.md"))) == 2
    [saved] = (tmp_path / "out").glob("*small-4b.json")
    made_with = Run.model_validate_json(saved.read_bytes())
    assert (made_with.model_digest, made_with.server_version) == ("abc", "0.40.18")
    assert made_with.options == {"seed": 42}
    # The commit hook rejects a file without a final newline.
    assert saved.read_bytes().endswith(b"}\n")


def test_a_model_name_with_slashes_still_makes_one_file(tmp_path: Path) -> None:
    result = run(tmp_path, CASE, "hf.co/org/model:Q4")

    assert result.exit_code == 0
    [saved] = (tmp_path / "out").rglob("*.json")
    assert saved.name.endswith("_hf.co-org-model-Q4.json")


def test_a_mistyped_section_stops_the_run(tmp_path: Path) -> None:
    result = run(tmp_path, CASE | {"sources": [["pump.md > Limit"]]}, "small:4b")

    assert result.exit_code == 1
    assert "limit: pump.md > Limit" in result.stderr


def test_a_mistyped_excluded_file_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def load(corpus: Corpus, repo: Path) -> list[Passage]:
        raise ValueError("excluded files that aren't in the documents: x.md")

    monkeypatch.setattr(command, "load_corpus", load)
    result = run(tmp_path, CASE, "small:4b")

    assert result.exit_code == 1
    assert "Error: excluded files that aren't in the documents: x.md" in result.stderr


def test_a_model_that_is_missing_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def details(self: OllamaModel) -> ModelDetails:
        raise ModelError("Ollama doesn't have small:4b")

    monkeypatch.setattr(OllamaModel, "details", details)
    result = run(tmp_path, CASE, "small:4b")

    assert result.exit_code == 1
    assert "Error: Ollama doesn't have small:4b" in result.stderr


def test_a_wrong_address_stops_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "localhost:11434")
    result = run(tmp_path, CASE, "small:4b")

    assert result.exit_code == 1
    assert result.stderr == (
        "Error: an Ollama address looks like http://127.0.0.1:11434; "
        "check --ollama-url or OLLAMA_BASE_URL\n"
    )


def test_a_case_set_can_bring_its_own_documents(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    page = tmp_path / "docs" / "pump.md"
    versions: list[str] = []
    for text in ("The limit is 350 bar.", "Today the limit is 350 bar."):
        page.write_text(f"# Limits\n{text}\n", encoding="utf-8")
        assert run(tmp_path, CASE, "small:4b").exit_code == 0
        [saved] = (tmp_path / "out").glob("*.json")
        versions.append(Run.model_validate_json(saved.read_bytes()).corpus)
        saved.unlink()

    assert versions[0] != versions[1]
    # Exact, so a new field on Passage can't change the labels that older runs were saved with.
    assert versions[0] == "docs 2b616389fecb"


def test_a_document_that_cannot_be_read_stops_the_run(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "pump.md").write_text("# Limits\nThe limit is 350 bar.\n")
    (tmp_path / "docs" / "oil.md").write_bytes(b"\xff\xfe")
    result = run(tmp_path, CASE, "small:4b")

    assert result.exit_code == 1
    assert "oil.md: it isn't UTF-8 text" in result.stderr


@pytest.mark.parametrize(
    ("extra", "name", "settings", "version"),
    [
        ((), "small-4b.json", Settings(), None),
        (("--passages", "15"), "small-4b_p15_s1.json", Settings(passages=15), None),
        (("--searches", "2"), "small-4b_p6_s2.json", Settings(searches=2), SEARCH_VERSION),
    ],
    ids=["today", "more-passages", "loop"],
)
def test_a_saved_run_says_how_it_searched(
    tmp_path: Path, extra: tuple[str, ...], name: str, settings: Settings, version: str | None
) -> None:
    assert run(tmp_path, CASE, "small:4b", extra=extra).exit_code == 0

    [saved] = (tmp_path / "out").glob("*.json")
    result = Run.model_validate_json(saved.read_bytes())
    assert saved.name.endswith(name)
    assert (result.settings, result.search_version) == (settings, version)
    assert isinstance(result.results[0].reply, Reply)
    assert bool(result.results[0].reply.searches) is (settings.searches > 1)


def test_downloaded_documents_are_labelled_by_their_manifest_and_their_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    corpus = '{"manifest": "corpus/manifest.toml", "files": "corpus/files"}'
    (tmp_path / "corpus.json").write_text(corpus)
    labels: list[str] = []
    for text in ("The limit is 350 bar.", "The limit is 360 bar."):
        page = Passage(file="week3.pdf", heading="Page 1", status=None, text=text)

        def load(corpus: PublicCorpus, repo: Path, page: Passage = page) -> list[Passage]:
            return [page]

        monkeypatch.setattr(command, "load_public", load)
        found, label = command._documents(tmp_path)  # pyright: ignore[reportPrivateUsage]
        assert found == [page]
        labels.append(label)

    assert all(label.startswith("corpus/manifest.toml ") for label in labels)
    assert labels[0] != labels[1]
