import io
import zipfile

import pytest
from pptx.util import Inches
from slides import add_box, add_equation, add_slide, add_smart_art, deck_bytes, new_deck

from agent_platform.adapters import powerpoint
from agent_platform.adapters.page_reader import UNUSABLE, UnreadablePagesError, read_pages
from agent_platform.adapters.powerpoint import read_powerpoint

READER = "agent_platform.adapters.powerpoint"


def test_each_slide_is_named_by_its_number_and_title() -> None:
    deck = new_deck()
    add_slide(deck, "Gradient\ndescent", "Step size\nMomentum")
    add_slide(deck, "", "No title here")

    assert read_pages(deck_bytes(deck), READER) == [
        ("Slide 1: Gradient descent", "Gradient\ndescent\nStep size\nMomentum"),
        ("Slide 2", "\nNo title here"),
    ]


@pytest.mark.parametrize("no", ["0", "false"])
def test_a_hidden_slide_is_read_and_says_so(no: str) -> None:
    deck = new_deck()
    slide = add_slide(deck, "Answers", "42")
    slide.element.set("show", no)  # pyright: ignore[reportUnknownMemberType]

    assert read_powerpoint(deck_bytes(deck)) == [("Slide 1 (hidden): Answers", "Answers\n42")]


def test_speaker_notes_are_read_after_the_slide() -> None:
    deck = new_deck()
    page = add_slide(deck, "Loss").notes_slide
    assert page.notes_text_frame is not None
    page.notes_text_frame.text = "Say why it is squared."
    add_box(page, "hdr", words("Printed on every page"))
    add_slide(deck, "Empty notes").notes_slide  # noqa: B018  Asking for it creates it.
    [(_, first), (_, second)] = read_powerpoint(deck_bytes(deck))

    assert first == "Loss\n\n\nSpeaker notes:\nSay why it is squared."
    assert "Speaker notes" not in second


def test_a_table_is_read_row_by_row() -> None:
    deck = new_deck()
    shapes = add_slide(deck, "Sizes").shapes
    table = shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(1)).table
    for row, column, text in ((0, 0, "Model"), (0, 1, "GB"), (1, 0, "Qwen3\n4B"), (1, 1, "2.6")):
        table.cell(row, column).text = text
    [(_, text)] = read_powerpoint(deck_bytes(deck))

    assert text.endswith("Model\tGB\nQwen3 4B\t2.6")


def test_boxes_inside_a_group_are_read() -> None:
    deck = new_deck()
    outer = add_slide(deck, "Parts").shapes.add_group_shape()
    box = outer.shapes.add_group_shape().shapes.add_textbox(*[Inches(1)] * 4)
    box.text_frame.text = "Deep inside"
    [(_, text)] = read_powerpoint(deck_bytes(deck))

    assert text.endswith("Deep inside")


def test_a_text_box_with_an_equation_is_read_once_and_keeps_its_meaning() -> None:
    half = "<m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f>"
    deck = new_deck()
    add_equation(add_slide(deck, "Loss"), "The learning rate is ", half)
    [(_, text)] = read_powerpoint(deck_bytes(deck))

    assert text.endswith("The learning rate is 1/2")
    assert "old" not in text


def words(text: str) -> str:
    return f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>"


def test_footers_are_left_out_so_a_slide_of_pictures_has_no_text() -> None:
    deck = new_deck()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for kind in ("ftr", "dt", "sldNum"):
        add_box(slide, kind, words("COMP 101"))

    assert read_powerpoint(deck_bytes(deck)) == [("Slide 1", "")]


def test_the_title_is_the_first_title_box_with_words() -> None:
    deck = new_deck()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    add_box(slide, "title", words(""))
    number = '<a:p><a:fld id="{1}" type="slidenum"><a:t>7</a:t></a:fld>'
    add_box(slide, "ctrTitle", f"{number}<a:r><a:t>Week</a:t></a:r><a:br/>{words('3')[5:]}")

    assert read_powerpoint(deck_bytes(deck)) == [("Slide 1: Week 3", "\nWeek\n3")]


def test_raised_and_lowered_text_never_joins_the_number_beside_it() -> None:
    def run(text: str, height: str) -> str:
        return f'<a:r><a:rPr baseline="{height}"/><a:t>{text}</a:t></a:r>'

    def read(*runs: str) -> str:
        deck = new_deck()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        add_box(slide, "body", f"<a:p>{''.join(runs)}</a:p>")
        [(_, text)] = read_powerpoint(deck_bytes(deck))
        return text

    assert read(run("10", "0"), run("3", "30000"), run("5", "0")) == "10^3 5"
    assert read(run("x", "0"), run("i+1", "-25000")) == "x_(i+1)"
    assert read(run("10", "0"), run("1", "30000"), run("0", "30000")) == "10^10"
    assert read(run("1", "0"), run("2", "-0")) == "12"


def test_a_number_written_before_an_equation_stays_apart_from_it() -> None:
    half = "<m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f>"
    deck = new_deck()
    add_equation(add_slide(deck, "Size"), "x is 2", half)
    [(_, text)] = read_powerpoint(deck_bytes(deck))

    assert text.endswith("x is 2 1/2")


def test_the_words_in_smart_art_are_read() -> None:
    deck = new_deck()
    add_smart_art(deck, add_slide(deck, "Steps"), "Collect", "Train")
    [(_, text)] = read_powerpoint(deck_bytes(deck))

    assert text.endswith("Collect\nTrain")


def test_a_file_locked_with_a_password_says_so() -> None:
    content = b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le")

    with pytest.raises(UnreadablePagesError, match="it's locked with a password"):
        read_pages(content, READER)


def test_a_file_from_an_old_powerpoint_is_not_called_locked() -> None:
    with pytest.raises(UnreadablePagesError, match=UNUSABLE):
        read_pages(b"\xd0\xcf\x11\xe0 an old .ppt", READER)


def test_an_open_file_that_only_mentions_the_mark_of_a_locked_one_is_read() -> None:
    content = deck_bytes(new_deck()) + "EncryptedPackage".encode("utf-16-le")

    assert read_powerpoint(content) == []


def test_a_damaged_file_says_so() -> None:
    whole = deck_bytes(new_deck())

    for content in (b"", b"junk", whole[: len(whole) // 2]):
        with pytest.raises(UnreadablePagesError, match=UNUSABLE):
            read_pages(content, READER)


def test_a_file_that_unpacks_to_too_much_is_refused_first(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(_: object) -> None:
        pytest.fail("it was unpacked")

    monkeypatch.setattr(powerpoint, "MAX_UNPACKED", 1_000)
    monkeypatch.setattr(powerpoint, "Presentation", never)
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("a.xml", b"0" * 600)
        packed.writestr("b.xml", b"0" * 600)

    with pytest.raises(ValueError, match="unpacks to too much"):
        read_powerpoint(file.getvalue())
