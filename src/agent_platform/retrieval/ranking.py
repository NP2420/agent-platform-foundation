"""Ranks passages against a question with BM25 keyword scoring."""

import math
import re
import unicodedata
from collections.abc import Sequence

from agent_platform.domain.passages import Passage

# Standard BM25 defaults: how fast repeats stop helping, and how much length matters.
K1 = 1.2
B = 0.75

_STOP_WORDS = frozenset(
    re.findall(
        r"\w+",
        "a an and are as at be by can did do does for from how in is it of on or the to we"
        " what when which who why will with",
    )
)
_ENDINGS = ("ing", "ed", "es", "s")


def tokenize(text: str) -> list[str]:
    """Lower-case words without stop words or simple endings, so "indexes" matches "indexed"."""
    normalized = unicodedata.normalize("NFKD", text).casefold()
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))

    tokens: list[str] = []
    for word in re.findall(r"[^\W\d_](?:\+\+|#)|[^\W_]+", normalized):
        if word not in _STOP_WORDS:
            ending = next((e for e in _ENDINGS if word.endswith(e)), "")
            tokens.append(word.removesuffix(ending) if len(word) - len(ending) >= 4 else word)
    return tokens


def bm25_scores(query: Sequence[str], documents: Sequence[Sequence[str]]) -> list[float]:
    """One score per document, in order. Repeating a word in the query changes nothing."""
    total = len(documents)
    if total == 0:
        return []

    average = sum(len(doc) for doc in documents) / total
    scores = [0.0] * total

    for word in dict.fromkeys(query):
        n = sum(1 for doc in documents if word in doc)
        rarity = math.log(1 + (total - n + 0.5) / (n + 0.5))

        for i, doc in enumerate(documents):
            tf = doc.count(word)
            if tf == 0:
                continue

            length = len(doc)

            points = rarity * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / average))

            scores[i] += points

    return scores


class KeywordSearch:
    """Finds the passages that share words with a query. File name and heading count as text.

    The passages are split into words once, here, because that is the slow part.
    """

    def __init__(self, passages: Sequence[Passage]) -> None:
        self._passages = tuple(passages)
        self._documents = [
            tokenize(f"{passage.file} {passage.heading} {passage.text}") for passage in passages
        ]

    async def search(self, query: str, limit: int) -> list[Passage]:
        """The best passages first. Equal scores keep their original order."""
        if limit < 1:
            raise ValueError("limit must be at least 1")

        scores = bm25_scores(tokenize(query), self._documents)
        ranked = [
            (score, passage)
            for score, passage in zip(scores, self._passages, strict=True)
            if score > 0
        ]
        ranked.sort(key=lambda item: -item[0])
        return [passage for _, passage in ranked[:limit]]
