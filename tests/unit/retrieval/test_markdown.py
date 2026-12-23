from pathlib import Path

import pytest

from agent_platform.retrieval.markdown import MAX_WORDS, load_markdown, split_markdown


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
