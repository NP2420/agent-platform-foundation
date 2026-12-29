import asyncio
from collections.abc import Sequence

import pytest

from agent_platform.domain.passages import Passage
from agent_platform.retrieval import ranking
from agent_platform.retrieval.ranking import KeywordSearch, bm25_scores, tokenize

# Lengths 2, 4, and 6, so the average is 4.
DOCUMENTS = [
    ["vacuum", "table"],
    ["vacuum", "vacuum", "vacuum", "index"],
    ["index", "table", "lock", "page", "row", "lock"],
]


def passage(text: str, *, file: str = "a.md", heading: str = "H") -> Passage:
    return Passage(file=file, heading=heading, status=None, text=text)


def find(query: str, passages: Sequence[Passage], limit: int = 5) -> list[Passage]:
    return asyncio.run(KeywordSearch(passages).search(query, limit))


def test_tokenize_drops_stop_words_and_simple_endings() -> None:
    assert tokenize("Which indexes are LOCKED by VACUUM?") == ["index", "lock", "vacuum"]


def test_tokenize_leaves_short_words_whole() -> None:
    assert tokenize("rows used") == ["rows", "used"]


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Poincaré naïve", ["poincare", "naive"]),
        # The accent is a character of its own, which PDFs often do.
        ("Poincare\u0301", ["poincare"]),
        ("the β term", ["β", "term"]),
        # A slanted beta from a formula, and a capital one.
        ("\U0001d6fd and \u0392", ["β", "β"]),
        # "fi" and "ff", each printed as one joined character.
        ("\ufb01nite di\ufb00erence", ["finite", "difference"]),
        ("C++ vs C#", ["c++", "vs", "c#"]),
        ("num_ctx page#anchor", ["num", "ctx", "page", "anchor"]),
    ],
    ids=[
        "accents",
        "accent-as-its-own-character",
        "greek",
        "greek-in-other-forms",
        "joined-letters",
        "language-names",
        "joining-marks",
    ],
)
def test_tokenize_keeps_letters_and_symbols_that_matter(text: str, words: list[str]) -> None:
    assert tokenize(text) == words


def test_scores_match_a_calculation_by_hand() -> None:
    # Rarity of "vacuum": ln(1 + (3 - 2 + 0.5) / (2 + 0.5)) = ln(1.6) = 0.4700.
    assert bm25_scores(["vacuum"], DOCUMENTS) == pytest.approx([0.5908617, 0.7385771, 0.0])


def test_scores_add_up_over_the_words_of_the_query() -> None:
    vacuum = bm25_scores(["vacuum"], DOCUMENTS)
    lock = bm25_scores(["lock"], DOCUMENTS)

    assert bm25_scores(["vacuum", "lock"], DOCUMENTS) == pytest.approx(
        [a + b for a, b in zip(vacuum, lock, strict=True)]
    )


def test_repeating_a_query_word_changes_nothing() -> None:
    assert bm25_scores(["lock", "lock"], DOCUMENTS) == bm25_scores(["lock"], DOCUMENTS)


def test_a_rare_word_is_worth_more_than_a_common_one() -> None:
    documents = [["common", "rare"], ["common", "other"], ["common", "other"]]

    assert bm25_scores(["rare"], documents)[0] > bm25_scores(["common"], documents)[0] > 0


@pytest.mark.parametrize("documents", [[], [[]], [[], ["lock"]]], ids=["none", "empty", "mixed"])
def test_empty_documents_score_zero(documents: list[list[str]]) -> None:
    scores = bm25_scores(["lock"], documents)

    assert [score > 0 for score in scores] == [bool(document) for document in documents]


def test_an_empty_query_scores_zero() -> None:
    assert bm25_scores([], DOCUMENTS) == [0.0, 0.0, 0.0]


def test_search_puts_the_best_passage_first() -> None:
    weak = passage("The lock is mentioned once among many other unrelated words here.")
    strong = passage("Lock modes: a lock blocks another lock.")

    assert find("lock", [weak, strong]) == [strong, weak]


def test_search_returns_at_most_the_limit() -> None:
    passages = [passage(f"lock {n}") for n in range(5)]

    assert len(find("lock", passages, limit=3)) == 3


def test_search_leaves_out_passages_that_share_no_word() -> None:
    assert find("lock", [passage("Nothing relevant.")]) == []


@pytest.mark.parametrize(
    "found",
    [passage("Text.", file="docs/vacuum.md"), passage("Text.", heading="Vacuum")],
    ids=["file", "heading"],
)
def test_search_looks_in_the_file_name_and_heading(found: Passage) -> None:
    assert find("vacuum", [passage("Text."), found]) == [found]


def test_search_keeps_the_original_order_of_ties() -> None:
    passages = [passage("lock", file=f"{name}.md") for name in ("c", "b", "d")]

    assert find("lock", passages) == passages


def test_search_matches_different_word_endings() -> None:
    found = passage("Indexed columns.")

    assert find("indexes", [found]) == [found]


def test_search_rejects_a_limit_below_one() -> None:
    with pytest.raises(ValueError, match="limit"):
        find("lock", [passage("lock")], limit=0)


def test_passages_are_split_into_words_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    split: list[str] = []

    def spy(text: str) -> list[str]:
        split.append(text)
        return tokenize(text)

    monkeypatch.setattr(ranking, "tokenize", spy)
    search = KeywordSearch([passage("lock")])
    for query in ("lock", "vacuum"):
        asyncio.run(search.search(query, 5))

    assert split == ["a.md H lock", "lock", "vacuum"]
