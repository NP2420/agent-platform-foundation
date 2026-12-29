import pytest
from pydantic import ValidationError

from agent_platform.domain.passages import Passage

HASH = "0123456789abcdef" * 4


def passage(page: int | None = None, content_hash: str | None = None) -> Passage:
    return Passage(
        file="a.pdf", heading="H", status=None, text="T", page=page, content_hash=content_hash
    )


def test_a_passage_can_have_a_page_and_a_hash() -> None:
    kept = passage(page=1, content_hash=HASH)

    assert (kept.page, kept.content_hash) == (1, HASH)


@pytest.mark.parametrize("page", [0, -1])
def test_pages_are_counted_from_one(page: int) -> None:
    with pytest.raises(ValidationError, match="page"):
        passage(page=page)


@pytest.mark.parametrize("content_hash", ["", HASH[1:], HASH.upper(), HASH + "\n"])
def test_a_hash_is_a_sha_256(content_hash: str) -> None:
    with pytest.raises(ValidationError, match="content_hash"):
        passage(content_hash=content_hash)
