from agent_platform.retrieval.pages import split_pages
from agent_platform.retrieval.splitting import MAX_WORDS

HASH = "0" * 64


def test_each_page_is_one_passage_that_names_the_page() -> None:
    passages = split_pages(
        "week3.pdf", [("Page 1", "Gradient descent\n\nStep size"), ("Page 2", "Momentum\n")], HASH
    )

    assert [(p.file, p.heading, p.page, p.text) for p in passages] == [
        ("week3.pdf", "Page 1", 1, "Gradient descent\n\nStep size"),
        ("week3.pdf", "Page 2", 2, "Momentum"),
    ]
    assert {p.content_hash for p in passages} == {HASH}


def test_a_page_without_text_still_counts() -> None:
    [passage] = split_pages("week3.pdf", [("1", ""), ("2", " \n"), ("3", "Momentum")], HASH)

    assert passage.page == 3


def test_every_part_of_a_long_page_keeps_its_number() -> None:
    line = " ".join(["word"] * 100)
    passages = split_pages("notes.pdf", [("1", "Short"), ("2", "\n".join([line] * 8))], HASH)

    assert [p.page for p in passages] == [1, 2, 2, 2]
    assert all(len(p.text.split()) <= MAX_WORDS for p in passages)


def test_a_very_long_title_is_cut_not_refused() -> None:
    [passage] = split_pages("week3.pptx", [("Slide 1: " + "x" * 600, "Momentum")], HASH)

    assert len(passage.heading) == 512
