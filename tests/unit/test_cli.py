import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from functools import partial
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from pdfs import make_pdf
from pydantic import SecretStr
from slides import add_slide, deck_bytes, new_deck
from typer.testing import CliRunner, Result

from agent_platform import asking, cli
from agent_platform.adapters import documents
from agent_platform.application.answering import HOSTED_PASSAGES, MAX_PASSAGES
from agent_platform.application.ports import ModelError, ModelReply, ModelUsage
from agent_platform.application.recording import record_run
from agent_platform.asking import MAX_QUESTION
from agent_platform.cli import RUNS, app
from agent_platform.domain.answers import Draft
from agent_platform.domain.events import ModelDetails, Setting
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.models.hosted import HostedModel
from agent_platform.models.ollama import OPTIONS, OllamaModel
from agent_platform.models.prompt import PROMPT_VERSION

REAL = Quote(passage=1, text="pressure is 350 bar")
USAGE = ModelUsage(
    load_ms=6_100, prompt_ms=2_249, prompt_tokens=1_904, answer_ms=12_000, answer_tokens=120
)
DETAILS = ModelDetails(
    digest="2bfd38a7daaf" + "0" * 52,
    server_version="0.40.18",
    settings=tuple(Setting(name=name, value=value) for name, value in OPTIONS.items()),
)
INVENTED = Quote(passage=1, text="pressure is 900 bar")


@pytest.fixture(autouse=True)
def elsewhere(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs are saved under the current folder, so tests must not run in the project's."""
    # Nothing is wrapped, whatever the terminal the tests run in.
    monkeypatch.setenv("COLUMNS", "1000")
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
    monkeypatch.setattr(cli, "PUBLIC_FOLDERS", tmp_path_factory.mktemp("settings") / "public.json")

    async def details(self: OllamaModel) -> ModelDetails:
        return DETAILS

    monkeypatch.setattr(OllamaModel, "details", details)


@pytest.fixture
def docs(tmp_path: Path) -> Path:
    (tmp_path / "pump.md").write_text("# Limits\nPump pressure is 350 bar.\n", encoding="utf-8")
    return tmp_path


def ask(
    monkeypatch: pytest.MonkeyPatch, docs: Path, reply: Draft | ModelError, *options: str
) -> Result:
    async def draft(self: OllamaModel, question: str, passages: Sequence[Passage]) -> ModelReply:
        if isinstance(reply, ModelError):
            raise reply
        return ModelReply(draft=reply, usage=USAGE)

    monkeypatch.setattr(OllamaModel, "draft", draft)
    return CliRunner().invoke(app, ["ask", "pump pressure?", "--docs", str(docs), *options])


def test_an_answer_is_shown_with_its_source(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert result.exit_code == 0
    assert (
        result.stdout
        == '  350 bar.\n\nQUOTES\n  [1] pump.md > Limits\n      "pressure is 350 bar"\n'
    )


def test_a_source_shows_its_document_status(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    text = "# Limits\n\n- **Status:** Superseded by new.md\n\nPump pressure is 350 bar.\n"
    (docs / "pump.md").write_text(text, encoding="utf-8")
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert result.stdout.endswith("\n      Document status: Superseded by new.md\n")


def test_an_unverified_answer_says_so_first(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    result = ask(monkeypatch, docs, Draft(answered=True, text="900 bar.", quotes=(INVENTED,)))

    assert result.stdout.startswith("UNVERIFIED")
    reason = "NOT VERIFIED: these words aren't in this passage"
    assert f'\n  [1] {reason}\n      "pressure is 900 bar"\n' in result.stdout


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "No answer found.\n"),
        ("The limit is 999.", "No answer found. This isn't checked:\n  The limit is 999.\n"),
    ],
    ids=["silent", "explained"],
)
def test_declining_is_a_normal_result(
    monkeypatch: pytest.MonkeyPatch, docs: Path, text: str, expected: str
) -> None:
    result = ask(monkeypatch, docs, Draft(answered=False, text=text, quotes=()))

    assert result.exit_code == 0
    assert result.stdout == expected


NOTHING = (
    "Error: nothing to search: found no text in .md, .pdf, or .pptx files in the --docs folder "
    "(hidden files and linked folders are skipped)\n"
)


@pytest.mark.parametrize("folder", [".venv", "guides/.private", ".git/guides"])
def test_hidden_folders_are_not_searched(
    monkeypatch: pytest.MonkeyPatch, docs: Path, folder: str
) -> None:
    (docs / folder).mkdir(parents=True)
    (docs / "pump.md").rename(docs / folder / "pump.md")
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert (result.exit_code, result.stdout, result.stderr) == (1, "", NOTHING)


@pytest.mark.parametrize(
    ("name", "text", "skipped"),
    [
        ("pump.txt", b"Pump pressure is 350 bar.", ""),
        ("blank.md", b"# Limits\n\n", ""),
        ("old.md", b"caf\xe9", "Skipped old.md: it isn't UTF-8 text.\n"),
    ],
    ids=["no Markdown", "no text", "all skipped"],
)
def test_nothing_to_search_is_never_an_answer(
    monkeypatch: pytest.MonkeyPatch, docs: Path, name: str, text: bytes, skipped: str
) -> None:
    (docs / "pump.md").unlink()
    (docs / name).write_bytes(text)
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert (result.exit_code, result.stdout, result.stderr) == (1, "", skipped + NOTHING)
    assert "\nFAILED\nnothing to search: " in show().stdout
    assert '"error_class":"invalid"' in the_file("events.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("question", ["", "  \n "], ids=["empty", "spaces"])
def test_a_blank_question_is_refused(docs: Path, question: str) -> None:
    result = CliRunner().invoke(app, ["ask", question, "--docs", str(docs)])

    assert result.exit_code == 2
    assert "the question is empty" in result.stderr
    assert not RUNS.exists()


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

    assert result.stdout.startswith("  350 bar.")
    assert result.stderr == (
        "Skipped a-link.md: it links to a file outside the folder.\n"
        "Skipped b-old.md: it isn't UTF-8 text.\n"
    )


def test_slides_without_text_are_called_slides(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    deck = new_deck()
    add_slide(deck, "Momentum")
    add_slide(deck, "")
    (docs / "week3.pptx").write_bytes(deck_bytes(deck))
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert result.stderr == "No text on slide 2 of week3.pptx: pictures, charts, or damaged.\n"


@pytest.mark.parametrize(
    ("blank", "said"),
    [(1, "page 2"), (3, "pages 2, 3, 4"), (12, "pages 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 and 2 more")],
)
def test_pages_without_text_are_named(
    monkeypatch: pytest.MonkeyPatch, docs: Path, blank: int, said: str
) -> None:
    (docs / "week3.pdf").write_bytes(make_pdf(["Momentum", *[""] * blank]))
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert result.stderr == f"No text on {said} of week3.pdf: pictures, charts, or damaged.\n"


def test_a_file_that_cannot_be_opened_says_why(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    def refuse(path: Path, inside: Path) -> bytes:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(documents, "_read", refuse)
    result = ask(monkeypatch, docs, Draft(answered=False, text="", quotes=()))

    assert result.stderr == f"Skipped pump.md: Permission denied.\n{NOTHING}"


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

    assert "\n  [1] pump.md > Li[2Jmits\n" in result.stdout
    assert "\n      Document status: ok\n" in result.stdout


FAKE = 'It is 900 bar.\n\nQUOTES\n  [1] pump.md > Limits\n      "pressure is 900 bar"'


def test_a_quote_cannot_write_our_headings(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    draft = Draft(answered=True, text="900 bar.", quotes=(Quote(passage=9, text=FAKE),))
    shown = ask(monkeypatch, docs, draft).stdout

    assert [line for line in at_the_margin(shown) if "UNVERIFIED" not in line] == ["QUOTES"]


def at_the_margin(text: str) -> list[str]:
    return [line for line in text.splitlines() if line[:1].strip()]


@pytest.mark.parametrize("answered", [True, False])
@pytest.mark.parametrize("line_break", ["\n", "\u2028", "\u2029"], ids=["usual", "line", "para"])
def test_a_model_cannot_write_our_headings(
    monkeypatch: pytest.MonkeyPatch, docs: Path, answered: bool, line_break: str
) -> None:
    text = FAKE.replace("\n", line_break)
    result = ask(monkeypatch, docs, Draft(answered=answered, text=text, quotes=()))

    [ours] = at_the_margin(result.stdout)
    assert ours.startswith("UNVERIFIED" if answered else "No answer found.")
    assert "\n  QUOTES\n" in result.stdout


@pytest.mark.parametrize(
    "filler", ["x", " ", "word ", "\u6c34"], ids=["x", "space", "words", "wide"]
)
def test_a_long_line_cannot_reach_the_margin_by_wrapping(
    monkeypatch: pytest.MonkeyPatch, docs: Path, filler: str
) -> None:
    monkeypatch.setenv("COLUMNS", "40")
    text = "It is" + filler * 60 + "QUOTES\n" + " " * 60 + "QUOTES"
    shown = ask(monkeypatch, docs, Draft(answered=False, text=text, quotes=())).stdout

    assert at_the_margin(shown) == ["No answer found. This isn't checked:"]
    # A letter such as this one fills two columns.
    assert max(len(line) + line.count("\u6c34") for line in shown.splitlines()) <= 40


def test_code_and_paths_stay_readable_when_wrapped(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    monkeypatch.setenv("COLUMNS", "40")
    text = (
        "\u2705 Set the limit, then run it: --no-save\rpump:\n\tlimit: more than one row can hold"
    )
    shown = ask(monkeypatch, docs, Draft(answered=False, text=text, quotes=())).stdout

    assert shown.splitlines()[1:] == [
        "  \u2705 Set the limit, then run it:",
        "  --no-save",
        "  pump:",
        "          limit: more than one row can",
        "          hold",
    ]


def test_a_saved_question_cannot_write_our_headings(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    ask(monkeypatch, docs, FINE)
    content = the_file("content.json")
    text = content.read_text(encoding="utf-8").replace(
        "pump pressure?", "pump?\\n\\nANSWER\\n900 bar"
    )
    content.write_text(text, encoding="utf-8")

    assert show().stdout.startswith(
        "QUESTION\n  pump?\n\n  ANSWER\n  900 bar\n\nANSWER\n  350 bar.\n"
    )


def test_a_file_name_cannot_pass_for_our_own_output(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    (docs / "pump.md").rename(docs / "a\n\nANSWERED.md")
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=(REAL,)))

    assert "\n  [1] a ANSWERED.md > Limits\n" in result.stdout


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
    assert result.stdout.startswith("  350 bar.")
    assert result.stderr == "This run wasn't fully saved: Not a directory.\n"


def test_an_old_question_that_cannot_be_deleted_is_mentioned(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    first, second = (RUNS / f"{name}.content.json" for name in ("first", "second"))
    for stuck, rest in ((first, ""), (second, " and 1 more")):
        stuck.mkdir(parents=True)
        os.utime(stuck, times=(0, 0))
        result = ask(monkeypatch, docs, FINE)

        assert result.stdout.startswith("  350 bar.")
        assert result.stderr == f"Couldn't delete an old question: {first}{rest}.\n"


@pytest.mark.parametrize("name", ["", "m" * 201, "m\udcff"], ids=["empty", "long", "unreadable"])
def test_a_model_name_that_could_not_be_saved_is_refused(
    monkeypatch: pytest.MonkeyPatch, docs: Path, name: str
) -> None:
    result = ask(monkeypatch, docs, FINE, "--model", name)

    assert result.exit_code == 2
    # GitHub's checks print in colour, so only words of one colour can be looked for.
    assert "AGENT_MODEL" in result.stderr
    assert "a model's name can't be empty, very long, or unreadable" in result.stderr
    assert not RUNS.exists()


def test_a_wrong_address_is_explained_without_repeating_it(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    result = ask(monkeypatch, docs, FINE, "--ollama-url", "me:secret@localhost:11434")

    assert result.exit_code == 2
    assert "OLLAMA_BASE_URL" in result.stderr
    assert "an Ollama address looks like http://127.0.0.1:11434" in result.stderr
    assert "secret" not in result.stderr
    assert not RUNS.exists()


def test_a_question_with_broken_characters_is_refused(docs: Path) -> None:
    result = CliRunner().invoke(app, ["ask", "caf\udce9", "--docs", str(docs)])

    assert result.exit_code == 2
    assert not RUNS.exists()


def public(folder: Path, *options: str, typed: str | None = None) -> Result:
    return CliRunner().invoke(app, ["public", str(folder), *options], input=typed)


def test_a_folder_is_marked_once_its_documents_were_shown(docs: Path) -> None:
    for number in range(20):
        (docs / f"{number}.md").touch()
    result = public(docs, typed="y\n")

    assert result.exit_code == 0
    assert f"{docs} holds 21 documents:\n  0.md\n" in result.stdout
    assert "\n  and 1 more\n" in result.stdout
    assert "already" in public(docs).stdout


@pytest.mark.parametrize("typed", ["\n", "n\n", ""], ids=["enter", "no", "nothing"])
def test_a_folder_is_not_marked_without_a_yes(docs: Path, typed: str) -> None:
    assert public(docs, typed=typed).exit_code == 1
    assert "already" not in public(docs, typed="n\n").stdout


def test_a_mark_is_taken_away(docs: Path) -> None:
    inside = docs / "inside"
    inside.mkdir()
    (inside / "a.md").touch()
    public(inside, typed="y\n")
    public(docs, typed="y\n")

    assert "still inside another marked folder" in public(inside, "--remove").stdout
    assert public(docs, "--remove").stdout == f"{docs} is no longer marked.\n"
    assert "isn't marked itself" in public(docs, "--remove").stderr


def test_a_folder_without_documents_is_not_marked(tmp_path: Path) -> None:
    result = public(tmp_path, typed="y\n")

    assert result.exit_code == 1
    assert "found no .md, .pdf, or .pptx files" in result.stderr


def test_a_damaged_list_of_marks_is_an_error(docs: Path) -> None:
    cli.PUBLIC_FOLDERS.write_text("?", encoding="utf-8")
    result = public(docs, typed="y\n")

    assert (result.exit_code, "is damaged" in result.stderr) == (1, True)


def test_a_link_is_shown_as_the_folder_it_leads_to(
    monkeypatch: pytest.MonkeyPatch, docs: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    link = tmp_path_factory.mktemp("links") / "current"
    link.symlink_to(docs)

    def moved(question: str) -> bool:
        link.unlink()
        link.symlink_to(docs.parent)
        return True

    monkeypatch.setattr("typer.confirm", moved)

    assert f"{docs} is marked as public" in public(link).stdout
    assert json.loads(cli.PUBLIC_FOLDERS.read_bytes()) == [str(docs)]


def test_the_mark_of_a_deleted_folder_can_be_taken_away(docs: Path) -> None:
    inside = docs / "inside"
    inside.mkdir()
    (inside / "a.md").touch()
    public(inside, typed="y\n")
    (inside / "a.md").unlink()
    inside.rmdir()

    assert public(inside, "--remove").exit_code == 0
    assert "can't be opened" in public(inside).stderr


@pytest.mark.parametrize("value", ["", "settings"])
def test_marks_are_never_looked_for_in_the_current_folder(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", value)

    assert cli.settings_folder() == Path.home() / ".config/agent-platform"


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[Sequence[Passage]]:
    """The passages of each call to the hosted model. The local one must not be asked."""
    calls: list[Sequence[Passage]] = []

    async def draft(self: HostedModel, question: str, passages: Sequence[Passage]) -> ModelReply:
        calls.append(passages)
        return ModelReply(draft=FINE, usage=ModelUsage(prompt_tokens=1_650, answer_tokens=185))

    monkeypatch.setattr(HostedModel, "draft", draft)
    monkeypatch.setattr(OllamaModel, "draft", None)
    monkeypatch.setenv("HOSTED_API_KEY", "sk-very-secret")
    return calls


@pytest.mark.parametrize(
    ("address", "said"),
    [
        ("http://192.168.1.20:11434", " at 192.168.1.20, without encryption."),
        ("https://models.example.com", " at models.example.com."),
        ("http://127.0.0.1:11434", None),
    ],
    ids=["in the open", "encrypted", "this computer"],
)
def test_a_person_is_told_when_text_leaves_this_computer(
    monkeypatch: pytest.MonkeyPatch, docs: Path, address: str, said: str | None
) -> None:
    told = f"Your question and passages will be sent to the Ollama{said}\n" if said else ""

    assert ask(monkeypatch, docs, FINE, "--ollama-url", address).stderr == told


def ask_hosted(docs: Path, *options: str) -> Result:
    command = ["ask", "pump pressure?", "--docs", str(docs), "--hosted", *options]
    return CliRunner().invoke(app, command)


def test_a_marked_folder_can_be_asked_about_with_the_hosted_model(
    docs: Path, sent: list[Sequence[Passage]]
) -> None:
    for number in range(HOSTED_PASSAGES):
        (docs / f"{number}.md").write_text(f"# Pump {number}\nThe pump.\n", encoding="utf-8")
    public(docs, typed="y\n")
    result = ask_hosted(docs)

    assert result.exit_code == 0
    assert "  350 bar.\n" in result.stdout
    assert [len(passages) for passages in sent] == [HOSTED_PASSAGES]
    assert (
        "\nMADE WITH\n"
        "  model         purdue/qwen3.8:27b\n"
        "  settings      temperature 0, seed 42, answer limit 1000\n"
    ) in show().stdout
    for file in RUNS.iterdir():
        assert "sk-very-secret" not in file.read_text(encoding="utf-8")


def test_an_unmarked_folder_is_refused_before_it_is_read(
    monkeypatch: pytest.MonkeyPatch, docs: Path, sent: list[Sequence[Passage]]
) -> None:
    monkeypatch.setattr(cli, "read_documents", None)
    monkeypatch.delenv("HOSTED_API_KEY")
    result = ask_hosted(docs)

    assert result.exit_code == 1
    assert "isn't marked as public, so nothing was read or sent" in result.stderr
    assert f"uv run agent public {docs}" in result.stderr
    assert sent == []


def test_a_link_from_a_marked_folder_does_not_get_round_the_mark(
    docs: Path, tmp_path_factory: pytest.TempPathFactory, sent: list[Sequence[Passage]]
) -> None:
    marked = tmp_path_factory.mktemp("marked")
    (marked / "a.md").write_text("# Pump\nPublic.\n", encoding="utf-8")
    (marked / "link").symlink_to(docs)
    (marked / "pump.md").symlink_to(docs / "pump.md")
    public(marked, typed="y\n")

    assert ask_hosted(marked / "link").exit_code == 1
    assert sent == []
    assert ask_hosted(marked).exit_code == 0
    assert [[passage.file for passage in passages] for passages in sent] == [["a.md"]]


@pytest.mark.parametrize("key", ["", "sk-v\u00e9ry-secret"], ids=["none", "damaged"])
def test_a_missing_or_damaged_key_is_an_error(
    monkeypatch: pytest.MonkeyPatch, docs: Path, sent: list[Sequence[Passage]], key: str
) -> None:
    public(docs, typed="y\n")
    monkeypatch.setenv("HOSTED_API_KEY", key)
    result = ask_hosted(docs)

    assert result.exit_code == 1
    assert "HOSTED_API_KEY" in result.stderr
    assert "secret" not in result.stderr
    assert sent == []


def test_a_local_model_cannot_be_chosen_for_the_hosted_service(
    monkeypatch: pytest.MonkeyPatch, docs: Path, sent: list[Sequence[Passage]]
) -> None:
    public(docs, typed="y\n")

    for option, value in (("--model", "another"), ("--ollama-url", "http://elsewhere")):
        assert ask_hosted(docs, option, value).exit_code == 2
    assert sent == []
    monkeypatch.setenv("AGENT_MODEL", "another")
    assert ask_hosted(docs).exit_code == 0


def test_damaged_marks_stop_the_hosted_model(docs: Path, sent: list[Sequence[Passage]]) -> None:
    cli.PUBLIC_FOLDERS.write_text("?", encoding="utf-8")

    assert "is damaged" in ask_hosted(docs).stderr
    assert sent == []


def test_a_folder_swapped_for_a_link_after_the_check_is_not_sent(
    monkeypatch: pytest.MonkeyPatch, docs: Path, sent: list[Sequence[Passage]]
) -> None:
    marked = docs / "marked"
    marked.mkdir()
    (marked / "a.md").write_text("# Pump\nPublic.\n", encoding="utf-8")
    public(marked, typed="y\n")
    key = cli.hosted_key

    def swap(text: str) -> SecretStr:
        (marked / "a.md").unlink()
        marked.rmdir()
        marked.symlink_to(docs)
        return key(text)

    monkeypatch.setattr(cli, "hosted_key", swap)

    assert "nothing to search" in ask_hosted(marked).stderr
    assert sent == []


def test_the_local_model_still_gets_fewer_passages(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    for number in range(HOSTED_PASSAGES):
        (docs / f"{number}.md").write_text(f"# Pump {number}\nThe pump.\n", encoding="utf-8")
    ask(monkeypatch, docs, FINE)
    answer = json.loads(the_file("content.json").read_text(encoding="utf-8"))["answer"]

    assert len(answer["passages"]) == MAX_PASSAGES


@pytest.fixture
def in_indiana(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "America/Indiana/Indianapolis")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def show(*arguments: str) -> Result:
    return CliRunner().invoke(app, ["show", *arguments])


def the_file(kind: str) -> Path:
    [file] = RUNS.glob(f"*.{kind}")
    return file


def test_a_saved_run_is_shown_as_it_was(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    asked = ask(monkeypatch, docs, FINE)
    shown = show()

    assert shown.exit_code == 0
    lines = shown.stdout.splitlines()
    assert lines[:4] == ["QUESTION", "  pump pressure?", "", "ANSWER"]
    assert asked.stdout in shown.stdout
    given = "PASSAGES THE MODEL WAS GIVEN\n  [1] pump.md > Limits (quoted)\n\nMADE WITH\n"
    assert given in shown.stdout
    assert [line.split()[0] for line in lines[-8:-2]] == [
        *("search", "model", "loading", "reading", "writing", "total")
    ]
    assert lines[-7].endswith(" s   qwen3:4b-q4_K_M")
    assert lines[-6:-3] == [
        "    loading it           6.1 s",
        "    reading the prompt   2.2 s   1,904 tokens",
        "    writing the answer  12.0 s   120 tokens",
    ]
    assert lines[-1].startswith(f"Run {the_file('events.jsonl').name.partition('.')[0]}, 20")


def test_a_question_that_takes_too_long_is_stopped(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    async def never(self: OllamaModel, question: str, passages: Sequence[Passage]) -> ModelReply:
        await asyncio.sleep(5)
        raise AssertionError("the time limit didn't stop it")

    monkeypatch.setattr(OllamaModel, "draft", never)
    monkeypatch.setattr(asking, "record_run", partial(record_run, seconds=0.01))
    asked = CliRunner().invoke(app, ["ask", "pump pressure?", "--docs", str(docs)])
    shown = show()

    assert asked.exit_code == 1
    assert asked.stdout == ""
    assert "Error: stopped, because this took longer than 0.01 seconds; a very" in asked.stderr
    assert "\nFAILED\nIt took longer than the time limit.\n" in shown.stdout
    assert re.search(r"\n  model +0\.\d s   qwen3:4b-q4_K_M\n", shown.stdout)


def test_a_stopped_run_is_shown_as_cancelled(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    async def stopped(self: OllamaModel, question: str, passages: Sequence[Passage]) -> ModelReply:
        raise KeyboardInterrupt

    monkeypatch.setattr(OllamaModel, "draft", stopped)
    asked = CliRunner().invoke(app, ["ask", "pump pressure?", "--docs", str(docs)])

    assert asked.exit_code == 130
    assert "\nCANCELLED\nIt was stopped before it finished.\n" in show().stdout


def test_what_made_the_answer_is_shown(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    ask(monkeypatch, docs, FINE)

    assert (
        "\nMADE WITH\n"
        "  model         qwen3:4b-q4_K_M (2bfd38a7daaf)\n"
        "  Ollama        0.40.18\n"
        "  settings      temperature 0, seed 42, context 8192, answer limit 1000\n"
        f"  instructions  {PROMPT_VERSION}\n"
        "\nTIME\n"
    ) in show().stdout


def test_a_run_from_before_the_details_were_saved_still_opens(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    ask(monkeypatch, docs, FINE)
    file = the_file("events.jsonl")
    events = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    [asked] = [event for event in events if event["type"] == "model.requested"]
    del asked["details"]
    asked["schema_version"] = 1
    file.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    shown = show()

    assert shown.exit_code == 0
    assert (
        "\nMADE WITH\n"
        "  model         qwen3:4b-q4_K_M\n"
        "  Ollama        not recorded\n"
        "  settings      not recorded\n"
        f"  instructions  {PROMPT_VERSION}\n"
    ) in shown.stdout


def test_a_model_that_is_not_on_this_computer_shows_no_ollama_version(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    async def details(self: OllamaModel) -> ModelDetails:
        return ModelDetails(settings=(Setting(name="max_tokens", value=1000),))

    monkeypatch.setattr(OllamaModel, "details", details)
    ask(monkeypatch, docs, FINE)

    assert (
        "\nMADE WITH\n"
        "  model         qwen3:4b-q4_K_M\n"
        "  settings      answer limit 1000\n"
        f"  instructions  {PROMPT_VERSION}\n"
    ) in show().stdout
    assert '"schema_version":3' in the_file("events.jsonl").read_text(encoding="utf-8")


def test_an_answer_without_quotes_has_no_empty_section(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    result = ask(monkeypatch, docs, Draft(answered=True, text="350 bar.", quotes=()))

    assert result.stdout.startswith("UNVERIFIED")
    assert "QUOTES" not in result.stdout


def test_only_a_quote_that_checks_out_marks_its_passage(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    ask(monkeypatch, docs, Draft(answered=True, text="900 bar.", quotes=(INVENTED,)))

    assert "\n  [1] pump.md > Limits\n\nMADE WITH" in show().stdout


def test_long_lines_stay_indented_in_a_narrow_terminal(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    monkeypatch.setenv("COLUMNS", "26")
    result = ask(monkeypatch, docs, FINE)

    assert result.stdout.endswith('\n  [1] pump.md > Limits\n      "pressure is 350\n      bar"\n')


@pytest.mark.usefixtures("in_indiana")
def test_the_time_of_asking_is_local(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    ask(monkeypatch, docs, FINE)
    events = the_file("events.jsonl")
    first, *rest = events.read_text(encoding="utf-8").splitlines()
    event = json.loads(first) | {"recorded_at": "2026-12-28T02:02:42Z"}
    events.write_text("\n".join([json.dumps(event), *rest]), encoding="utf-8")

    assert show().stdout.splitlines()[-1].endswith(", 2026-12-27 21:02 EST")


def test_the_newest_run_is_shown_unless_one_is_named(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    ask(monkeypatch, docs, FINE)
    old = the_file("events.jsonl")
    os.utime(old, times=(0, 0))
    old_id = old.name.partition(".")[0]
    ask(monkeypatch, docs, ModelError("Can't reach Ollama"))

    assert "\nFAILED\nCan't reach Ollama\n" in show().stdout
    assert f"\nRun {old_id}, " in show(old_id).stdout


def test_a_run_that_was_cut_short_still_shows_its_question(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    ask(monkeypatch, docs, ModelError("Can't reach Ollama"))
    events = the_file("events.jsonl")
    lines = events.read_text(encoding="utf-8").splitlines()
    events.write_text("\n".join(lines[:3]), encoding="utf-8")
    shown = show()

    assert shown.stdout.startswith("QUESTION\n  pump pressure?\n")
    assert "\nNOT FINISHED\n" in shown.stdout
    assert "  model " not in shown.stdout


def test_the_times_outlive_the_question(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    ask(monkeypatch, docs, FINE)
    the_file("content.json").unlink()
    shown = show()

    assert shown.exit_code == 0
    assert "The question and answer are no longer saved.\n" in shown.stdout
    assert "  writing the answer  12.0 s   120 tokens\n" in shown.stdout


@pytest.mark.parametrize("kind", ["events.jsonl", "content.json"])
@pytest.mark.parametrize(
    ("old", "new"), [(r'version":( ?)1', r'version":\g<1>2'), ("{", "")], ids=["newer", "damaged"]
)
def test_a_file_that_cannot_be_read_is_refused(
    monkeypatch: pytest.MonkeyPatch, docs: Path, kind: str, old: str, new: str
) -> None:
    ask(monkeypatch, docs, FINE)
    file = the_file(kind)
    text, changes = re.subn(old, new, file.read_text(encoding="utf-8"), count=1)
    assert changes == 1
    file.write_text(text, encoding="utf-8")
    shown = show()

    assert (shown.exit_code, shown.stdout) == (1, "")
    assert shown.stderr.startswith(f"Error: {file} is damaged, or was saved by another version")


def test_a_history_with_a_gap_is_refused(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    ask(monkeypatch, docs, FINE)
    events = the_file("events.jsonl")
    first, _, *rest = events.read_text(encoding="utf-8").splitlines()
    events.write_text("\n".join([first, *rest]), encoding="utf-8")

    assert show().stderr == "Error: Event sequence numbers must be consecutive, starting at 1.\n"


def test_a_run_that_is_not_there_is_an_error(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    assert "there are no saved runs in .data/runs" in show().stderr
    ask(monkeypatch, docs, FINE)
    missing = "01a2ba62-b893-7051-882f-e4069bced10f"

    assert show(missing).stderr == f"Error: there is no saved run {missing} in .data/runs\n"


@pytest.mark.parametrize("name", ["../secrets", "8b2f0e3c-5c0e-4f5e-9d0a-1c2d3e4f5a6b"])
def test_something_that_is_not_a_run_id_is_refused(name: str) -> None:
    result = show(name)

    assert result.exit_code == 2
    assert "a run's ID is the start of its file names" in result.stderr


def test_a_folder_where_a_run_should_be_is_one_clear_line() -> None:
    run_id = "01a2ba62-b893-7051-882f-e4069bced10f"
    file = RUNS / f"{run_id}.events.jsonl"
    file.mkdir(parents=True)

    assert show(run_id).stderr == f"Error: {file} can't be read: Is a directory\n"


def test_a_bug_is_shown_later_as_a_failure(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    def load_nothing(folder: Path) -> list[Passage]:
        raise RuntimeError("Pump pressure is 350 bar.")

    monkeypatch.setattr(cli, "_load", load_nothing)
    result = ask(monkeypatch, docs, FINE)

    assert isinstance(result.exception, RuntimeError)
    assert "\nFAILED\nAn unexpected error stopped this run\n" in show().stdout
    assert "pressure" not in the_file("events.jsonl").read_text(encoding="utf-8")


def test_control_codes_in_a_question_are_not_replayed(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    ask(monkeypatch, docs, FINE)
    content = the_file("content.json")
    text = content.read_text(encoding="utf-8").replace("pump pressure?", "pump\\u001b[2K?")
    content.write_text(text, encoding="utf-8")

    assert show().stdout.startswith("QUESTION\n  pump[2K?\n")


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


def serve(
    monkeypatch: pytest.MonkeyPatch, docs: Path, use: Callable[[FastAPI], None], port: int
) -> Result:
    """Starts the page, with `use` in place of the server's own loop."""

    def run(server: uvicorn.Server, sockets: list[socket.socket]) -> None:
        # Nothing but this computer may reach the page.
        assert [each.getsockname() for each in sockets] == [("127.0.0.1", port)]
        assert isinstance(server.config.app, FastAPI)
        use(server.config.app)

    monkeypatch.setattr(uvicorn.Server, "run", run)
    return CliRunner().invoke(app, ["web", "--docs", str(docs), "--port", str(port)])


def test_the_page_is_only_for_this_computer(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    served: list[FastAPI] = []
    port = free_port()

    result = serve(monkeypatch, docs, served.append, port)

    assert result.exit_code == 0
    assert result.stdout == f"Open http://127.0.0.1:{port} in your browser. Ctrl+C stops it.\n"
    assert len(served) == 1


def test_ctrl_c_is_an_ordinary_way_to_stop(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    def stop(served: FastAPI) -> None:
        raise KeyboardInterrupt

    assert serve(monkeypatch, docs, stop, free_port()).exit_code == 0


def test_a_port_that_is_taken_is_explained(monkeypatch: pytest.MonkeyPatch, docs: Path) -> None:
    served: list[FastAPI] = []
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        result = serve(monkeypatch, docs, served.append, port)

    # Nothing may say that the page is open.
    assert (result.exit_code, result.stdout, served) == (1, "", [])
    assert result.stderr == (f"Error: port {port} is already in use; choose another with --port\n")


def test_the_page_answers_like_the_command_and_saves_the_run(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    async def draft(self: OllamaModel, question: str, passages: Sequence[Passage]) -> ModelReply:
        return ModelReply(draft=FINE, usage=USAGE)

    replies: list[httpx.Response] = []

    def use(served: FastAPI) -> None:
        async def ask_twice() -> None:
            # Read once, when the server starts.
            (docs / "pump.md").unlink()
            transport = httpx.ASGITransport(served)
            origin = "http://localhost:8000"
            async with httpx.AsyncClient(transport=transport, base_url=origin) as client:
                for _ in range(2):
                    sent = {"question": "pump pressure?"}
                    replies.append(await client.post("/ask", json=sent, headers={"origin": origin}))

        asyncio.run(ask_twice())

    monkeypatch.setattr(OllamaModel, "draft", draft)
    assert serve(monkeypatch, docs, use, free_port()).exit_code == 0
    bodies = [reply.json() for reply in replies]
    assert [body["answer"]["text"] for body in bodies] == [FINE.text] * 2
    assert {body["run_id"] for body in bodies} == {
        file.name.removesuffix(".content.json") for file in RUNS.glob("*.content.json")
    }


def test_the_other_commands_start_without_the_web_server() -> None:
    program = "import sys, agent_platform.cli; print({'uvicorn', 'fastapi'} & set(sys.modules))"
    command = [sys.executable, "-c", program]
    done = subprocess.run(command, capture_output=True, text=True)  # noqa: S603

    assert (done.returncode, done.stdout) == (0, "set()\n")


def test_the_page_shows_only_the_sources_of_a_saved_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "pump.pdf").write_bytes(make_pdf(["Pump pressure is 350 bar."]))
    asked = ask(monkeypatch, tmp_path, FINE)
    [saved] = RUNS.glob("*.content.json")
    run_id = saved.name.removesuffix(".content.json")
    replies: list[int] = []

    def use(served: FastAPI) -> None:
        async def look() -> None:
            transport = httpx.ASGITransport(served)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as page:
                unknown = "019c0000-0000-7000-8000-000000000000"
                for path in (f"{run_id}/1", f"{run_id}/0", f"{run_id}/2", f"{unknown}/1"):
                    replies.append((await page.get(f"/source/{path}")).status_code)

        asyncio.run(look())

    assert serve(monkeypatch, tmp_path, use, free_port()).exit_code == 0
    assert asked.exit_code == 0
    assert replies == [200, 404, 404, 404]


def test_a_mark_given_on_the_page_is_saved_beside_the_run(
    monkeypatch: pytest.MonkeyPatch, docs: Path
) -> None:
    ask(monkeypatch, docs, FINE)
    [saved] = RUNS.glob("*.content.json")
    run_id = saved.name.removesuffix(".content.json")

    def use(served: FastAPI) -> None:
        async def give() -> None:
            home = "http://localhost"
            transport = httpx.ASGITransport(served)
            async with httpx.AsyncClient(transport=transport, base_url=home) as page:
                sent = {"good": False, "note": "It's 351."}
                await page.post(f"/mark/{run_id}", json=sent, headers={"origin": home})

        asyncio.run(give())

    assert serve(monkeypatch, docs, use, free_port()).exit_code == 0
    assert "It's 351." in (RUNS / f"{run_id}.mark.json").read_text(encoding="utf-8")


def test_the_page_needs_something_to_search(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["web", "--docs", str(tmp_path)])

    assert (result.exit_code, result.stderr) == (1, NOTHING)
