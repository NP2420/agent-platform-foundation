from pathlib import Path

import pytest

from agent_platform.evals.cases import Case, Category, load_cases

ANSWERED = (
    '{"id": "pump-limit", "category": "single-source", "question": "What is the limit?", '
    '"should_answer": true, "facts": [["350 bar", "35 MPa"]], "sources": [["pump.md > Limits"]]}'
)
DECLINED = (
    '{"id": "pump-price", "category": "unanswerable", "question": "What does it cost?", '
    '"should_answer": false}'
)


def write(folder: Path, *lines: str) -> Path:
    path = folder / "cases.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_cases_load_in_order_and_blank_lines_are_skipped(tmp_path: Path) -> None:
    assert load_cases(write(tmp_path, ANSWERED, "", DECLINED)) == [
        Case(
            id="pump-limit",
            category=Category.SINGLE_SOURCE,
            question="What is the limit?",
            should_answer=True,
            facts=(("350 bar", "35 MPa"),),
            sources=(("pump.md > Limits",),),
        ),
        Case(
            id="pump-price",
            category=Category.UNANSWERABLE,
            question="What does it cost?",
            should_answer=False,
        ),
    ]


def test_repeated_ids_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="repeated case IDs: pump-price"):
        load_cases(write(tmp_path, DECLINED, ANSWERED, DECLINED))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"facts": [["350 bar", "35 MPa"]]', '"facts": []'),
        ('"sources": [["pump.md > Limits"]]', '"sources": []'),
        ('"should_answer": true', '"should_answer": false'),
        ('[["350 bar", "35 MPa"]]', "[[]]"),
        ("pump-limit", "Pump Limit"),
    ],
    ids=["no-facts", "no-sources", "declined-with-facts", "empty-group", "bad-id"],
)
def test_a_case_that_contradicts_itself_is_rejected(tmp_path: Path, old: str, new: str) -> None:
    assert old in ANSWERED
    with pytest.raises(ValueError, match="validation error"):
        load_cases(write(tmp_path, ANSWERED.replace(old, new)))


def test_a_declined_case_with_only_sources_is_rejected(tmp_path: Path) -> None:
    case = DECLINED.replace("false}", 'false, "sources": [["pump.md > Limits"]]}')

    with pytest.raises(ValueError, match="should be declined"):
        load_cases(write(tmp_path, case))
