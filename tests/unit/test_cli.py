import os
from collections.abc import Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from agent_platform.application.ports import ModelError
from agent_platform.cli import MAX_MODEL_NAME, MAX_QUESTION, RUNS, app
from agent_platform.domain.answers import Draft
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.models.ollama import OllamaModel

REAL = Quote(passage=1, text="pressure is 350 bar")
INVENTED = Quote(passage=1, text="pressure is 900 bar")


@pytest.fixture(autouse=True)
def elsewhere(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs are saved under the current folder, so tests must not run in the project's."""
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))


@pytest.fixture
def docs(tmp_path: Path) -> Path:
    (tmp_path / "pump.md").write_text("# Limits\nPump pressure is 350 bar.\n", encoding="utf-8")
    return tmp_path


def ask(
    monkeypatch: pytest.MonkeyPatch, docs: Path, reply: Draft | ModelError, *options: str
) -> Result:
    async def draft(self: OllamaModel, question: str, passages: Sequence[Passage]) -> Draft:
        if isinstance(reply, ModelError):
            raise reply
        return reply

    monkeypatch.setattr(OllamaModel, "draft", draft)
    return CliRunner().invoke(app, ["ask", "pump pressure?", "--docs", str(docs), *options])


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


def test_a_file_that_cannot_be_used_is_skipped_and_named(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    outside = docs.parent / "outside.md"
    outside.write_text("Pump pressure is 900 bar.", encoding="utf-8")
    (docs / "a-link.md").symlink_to(outside)
    (docs / "b-old.md").write_bytes(b"caf\xe9")
    (docs / "c-folder.md").mkdir()
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert result.stdout.startswith("350 bar.")
    assert result.stderr == (
        "Skipped a-link.md: it links to a file outside the folder.\n"
        "Skipped b-old.md: it isn't UTF-8 text.\n"
    )


def test_a_file_that_cannot_be_opened_says_why(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    def refuse(self: Path, **_: object) -> str:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_text", refuse)
    result = ask(monkeypatch, docs, Draft(answered=False, text="", quotes=()))

    assert result.stderr == "Skipped pump.md: Permission denied.\n"


def test_control_codes_never_reach_the_terminal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    codes = "\x1b[2J\x07\x9b\r\u202e"
    source = f"# Li{codes}mits\n**Status:** o{codes}k\n\nPump pressure is 350 bar.\n"
    (tmp_path / "pump.md").write_text(source, encoding="utf-8", newline="")
    quotes = (REAL, Quote(passage=1, text=f"900 bar{codes}"))
    for answered in (True, False):
        reply = Draft(answered=answered, text=f"{codes}Fine.", quotes=quotes)
        result = ask(monkeypatch, tmp_path, reply)

        assert "Fine." in result.stdout
        assert not set("\x1b\x07\x9b\r\u202e") & set(result.stdout)


def test_a_heading_with_control_codes_is_still_shown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = "# Li\x1b[2Jmits\n- **Status:** o\x07k\n\nPump pressure is 350 bar.\n"
    (tmp_path / "pump.md").write_text(source, encoding="utf-8")
    result = ask(monkeypatch, tmp_path, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert "\n  pump.md > Li[2Jmits\n  Document status: ok\n" in result.stdout


def test_a_file_name_cannot_pass_for_our_own_output(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    (docs / "pump.md").rename(docs / "a\n\nANSWERED.md")
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert "\n  a ANSWERED.md > Limits\n" in result.stdout


def test_a_pasted_document_is_not_a_question(docs: Path) -> None:
    result = CliRunner().invoke(app, ["ask", "p" * (MAX_QUESTION + 1), "--docs", str(docs)])

    assert result.exit_code == 2
    assert "2,000 characters" in result.stderr


def saved() -> list[str]:
    """The endings of the saved files' names, without the run ID."""
    return sorted(file.name.partition(".")[2] for file in RUNS.glob("[!.]*"))


FINE = Draft(answered=True, text="350 bar.", quotes=(REAL,))


def test_a_run_is_saved_unless_told_not_to(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    unsaved = ask(monkeypatch, docs, FINE, "--no-save")
    assert not RUNS.exists()

    shown = ask(monkeypatch, docs, FINE)
    assert saved() == ["content.json", "events.jsonl"]
    assert (shown.stdout, shown.stderr) == (unsaved.stdout, unsaved.stderr)


def test_a_failed_run_is_saved_too(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    ask(monkeypatch, docs, ModelError("Can't reach Ollama"))

    [events] = RUNS.glob("*.events.jsonl")
    assert '"type":"run.failed"' in events.read_text(encoding="utf-8").splitlines()[-1]


@pytest.mark.parametrize("option", ["--save", "--no-save"])
def test_old_questions_are_deleted_at_the_start(
    monkeypatch: pytest.MonkeyPatch, docs: Path, option: str
) -> None:
    RUNS.mkdir(parents=True)
    old = RUNS / "old.content.json"
    old.touch()
    os.utime(old, times=(0, 0))
    ask(monkeypatch, docs, FINE, option)

    assert not old.exists()


def test_the_answer_still_arrives_when_it_cannot_be_saved(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    RUNS.parent.touch()
    result = ask(monkeypatch, docs, FINE)

    assert result.exit_code == 0
    assert result.stdout.startswith("350 bar.")
    assert result.stderr == "This run wasn't fully saved: Not a directory.\n"


def test_an_old_question_that_cannot_be_deleted_is_mentioned(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    stuck = RUNS / "stuck.content.json"
    stuck.mkdir(parents=True)
    os.utime(stuck, times=(0, 0))
    result = ask(monkeypatch, docs, FINE)

    assert result.stdout.startswith("350 bar.")
    assert result.stderr == "Couldn't delete old questions in .data/runs: Is a directory.\n"


@pytest.mark.parametrize("name", ["", "m" * (MAX_MODEL_NAME + 1)], ids=["empty", "long"])
def test_a_model_name_has_a_sensible_length(
    monkeypatch: pytest.MonkeyPatch, docs: Path, name: str
) -> None:
    assert ask(monkeypatch, docs, FINE, "--model", name).exit_code == 2


def test_a_question_with_broken_characters_is_refused(docs: Path) -> None:
    result = CliRunner().invoke(app, ["ask", "caf\udce9", "--docs", str(docs)])

    assert result.exit_code == 2
    assert not RUNS.exists()
