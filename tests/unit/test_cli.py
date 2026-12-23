from collections.abc import Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from agent_platform.application.ports import ModelError
from agent_platform.cli import app
from agent_platform.domain.answers import Draft
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.models.ollama import OllamaModel

REAL = Quote(passage=1, text="pressure is 350 bar")
INVENTED = Quote(passage=1, text="pressure is 900 bar")


@pytest.fixture
def docs(tmp_path: Path) -> Path:
    (tmp_path / "pump.md").write_text("# Limits\nPump pressure is 350 bar.\n", encoding="utf-8")
    return tmp_path


def ask(monkeypatch: pytest.MonkeyPatch, docs: Path, reply: Draft | ModelError) -> Result:
    async def draft(self: OllamaModel, question: str, passages: Sequence[Passage]) -> Draft:
        if isinstance(reply, ModelError):
            raise reply
        return reply

    monkeypatch.setattr(OllamaModel, "draft", draft)
    return CliRunner().invoke(app, ["ask", "pump pressure?", "--docs", str(docs)])


def test_an_answer_is_shown_with_its_source(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert result.exit_code == 0
    assert result.stdout == '350 bar.\n\n  pump.md > Limits\n  "pressure is 350 bar"\n'


def test_a_source_shows_its_document_status(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    text = "# Limits\n\n- **Status:** Superseded by new.md\n\nPump pressure is 350 bar.\n"
    (docs / "pump.md").write_text(text, encoding="utf-8")
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert "pump.md > Limits\n  Document status: Superseded by new.md\n" in result.stdout


def test_an_unverified_answer_says_so_first(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    result = ask(monkeypatch, docs, Draft(answered=True, text="900 bar.", quotes=(INVENTED,)))

    assert result.stdout.startswith("UNVERIFIED")
    assert 'not_found (passage 1)\n  "pressure is 900 bar"' in result.stdout


@pytest.mark.parametrize("text", ["", "No pressure is given."])
def test_declining_is_a_normal_result(
    monkeypatch: pytest.MonkeyPatch, docs: Path, text: str
) -> None:
    result = ask(monkeypatch, docs, Draft(answered=False, text=text, quotes=()))

    assert result.exit_code == 0
    assert result.stdout == "\n".join(["The documents don't answer this.", text]).rstrip() + "\n"


def test_hidden_folders_are_not_searched(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    (docs / ".venv").mkdir()
    (docs / "pump.md").rename(docs / ".venv" / "pump.md")
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert result.stdout == "The documents don't answer this.\n"


def test_a_model_failure_exits_with_an_error(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    result = ask(monkeypatch, docs, ModelError("Can't reach Ollama"))

    assert result.exit_code == 1
    assert "Error: Can't reach Ollama" in result.stderr
