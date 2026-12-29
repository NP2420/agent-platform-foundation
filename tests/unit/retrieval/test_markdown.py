import time
from pathlib import Path

import pytest

from agent_platform.retrieval.markdown import (
    MAX_CHARACTERS,
    MAX_WORDS,
    load_markdown,
    split_markdown,
)


def test_each_heading_starts_a_passage() -> None:
    passages = split_markdown("guide.md", "Intro.\n\n# One\nFirst.\n\n## Two ##\nSecond.\n")

    assert [(p.heading, p.text) for p in passages] == [
        ("guide", "Intro."),
        ("One", "First."),
        ("Two", "Second."),
    ]


def test_a_heading_with_no_text_makes_no_passage() -> None:
    assert [p.heading for p in split_markdown("a.md", "# Empty\n\n## Full\nText.\n")] == ["Full"]


@pytest.mark.parametrize(
    "block",
    [
        "```bash\n# a comment\n~~~\n# still code\n```",
        "~~~\n# a comment\n~~~",
        "````md\n```\n# still code\n```\n````",
        "- item\n  ```\n  # indented\n  ```",
        "```inline``` code opens no block",
    ],
    ids=["backticks", "tildes", "nested", "in-a-list", "inline"],
)
def test_only_headings_outside_code_blocks_count(block: str) -> None:
    passages = split_markdown("a.md", f"# Setup\n{block}\n# Next\nDone.\n")

    assert [p.heading for p in passages] == ["Setup", "Next"]


def test_a_long_section_is_split_without_losing_lines() -> None:
    lines = [f"line {n} " + "word " * 98 for n in range(10)]
    passages = split_markdown("a.md", "# Long\n" + "\n".join(lines))

    assert len(passages) > 1
    assert all(p.heading == "Long" for p in passages)
    assert all(len(p.text.split()) <= MAX_WORDS for p in passages)
    assert "\n".join(p.text for p in passages).split() == " ".join(lines).split()


def test_every_passage_carries_its_documents_status() -> None:
    source = "# Old\n\n- **Status:** Superseded by ADR 2\n\n## Decision\nUse mypy.\n"

    assert [p.status for p in split_markdown("a.md", source)] == ["Superseded by ADR 2"] * 2
    assert split_markdown("b.md", "# New\nNo status line.\n")[0].status is None


def test_files_load_in_a_fixed_order_with_relative_paths(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    first, second = tmp_path / "docs" / "a.md", tmp_path / "docs" / "b.md"
    first.write_text("# A\nAlpha.\n", encoding="utf-8")
    second.write_text("# B\nBeta.\n", encoding="utf-8")

    passages = load_markdown(tmp_path, [second, first])

    assert [p.file for p in passages] == ["docs/a.md", "docs/b.md"]


def test_a_long_line_is_split_between_words() -> None:
    line = " ".join(f"word{'x' * (n % 40)}" for n in range(3_000))
    passages = split_markdown("a.md", f"# Data\n{line}\n")

    assert all(len(p.text) <= MAX_CHARACTERS for p in passages)
    assert " ".join(p.text for p in passages).split() == line.split()


@pytest.mark.parametrize("text", ["x" * 60_000, "\n".join(["y" * 1_000] * 100)])
def test_data_without_spaces_is_split_without_losing_any(text: str) -> None:
    passages = split_markdown("a.md", f"# Data\n{text}\n")

    assert all(len(p.text) <= MAX_CHARACTERS for p in passages)
    assert "".join("".join(p.text.split()) for p in passages) == "".join(text.split())


@pytest.mark.parametrize("marker", ["# ", "```"])
def test_a_split_line_never_starts_a_heading_or_a_code_block(marker: str) -> None:
    line = "x" * (MAX_CHARACTERS - 1) + f" {marker}" + "important " * 300
    passages = split_markdown("a.md", f"# One\n{line}\n# Two\nLast.\n")

    assert {p.heading for p in passages} == {"One", "Two"}
    assert sum(p.text.split().count("important") for p in passages) >= 299


def test_a_very_long_heading_or_status_is_cut_short() -> None:
    [passage] = split_markdown("a.md", f"# {'h' * 600}\n**Status:** {'s' * 2_000}\n")

    assert passage.heading == "h" * 512
    assert passage.status == "s" * 1_024


def test_a_byte_order_mark_does_not_hide_the_first_heading(tmp_path: Path) -> None:
    (tmp_path / "a.md").write_bytes(b"\xef\xbb\xbf# Title\nBody.\n")

    assert [p.heading for p in load_markdown(tmp_path, [tmp_path / "a.md"])] == ["Title"]


@pytest.mark.parametrize("start", ["# Limits", "**Status:** Accepted"], ids=["heading", "status"])
def test_a_long_run_of_spaces_cannot_freeze_the_search(start: str) -> None:
    source = f"{start}{' ' * 100_000}end\nText.\n"
    started = time.perf_counter()
    split_markdown("guide.md", source)

    # A few milliseconds. The patterns used before needed over 30 seconds.
    assert time.perf_counter() - started < 5


@pytest.mark.parametrize(
    ("line", "heading"),
    [("# C #", "C"), ("## A # B ##  ", "A # B"), ("# #tag", "#tag"), ("# ###", "guide")],
)
def test_marks_that_close_a_heading_are_left_out(line: str, heading: str) -> None:
    assert [p.heading for p in split_markdown("guide.md", f"{line}\nText.\n")] == [heading]


def test_a_blank_status_is_no_status() -> None:
    assert [p.status for p in split_markdown("guide.md", "Text.\n**Status:** \n")] == [None]


def test_spaces_after_a_status_are_left_out() -> None:
    [passage] = split_markdown("guide.md", "- **Status:** Accepted  \nText.\n")

    assert passage.status == "Accepted"
