import io
import time
from pathlib import Path

import pytest
from pdfs import make_pdf
from PIL import Image

from agent_platform.adapters import page_reader
from agent_platform.adapters.page_reader import (
    UNUSABLE,
    UnreadablePagesError,
    draw_page,
    read_pages,
)

PDF = "agent_platform.adapters.pdf"
SERVE = "from agent_platform.adapters.worker import serve\n"


@pytest.fixture
def worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A module that can be run in place of the real reader, to misbehave on purpose."""
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    return tmp_path / "misbehaving.py"


def test_each_page_of_a_pdf_is_read_in_order() -> None:
    pages = read_pages(make_pdf(["Gradient descent\nStep size", "", "Momentum"]), PDF)

    assert pages == [
        ("Page 1", "Gradient descent\nStep size"),
        ("Page 2", ""),
        ("Page 3", "Momentum"),
    ]


def test_a_pdf_that_needs_a_password_says_so() -> None:
    with pytest.raises(UnreadablePagesError, match="it's locked with a password"):
        read_pages(make_pdf(["Marks"], locked=True), PDF)


@pytest.mark.parametrize(
    "content", [b"", b"not a PDF", b"%PDF-1.4\n%%EOF\n"], ids=["empty", "text", "cut short"]
)
def test_a_damaged_pdf_says_so(content: bytes) -> None:
    with pytest.raises(UnreadablePagesError, match=UNUSABLE):
        read_pages(content, PDF)


@pytest.mark.parametrize(
    "source",
    [
        "import os; os.abort()",
        "print('half an ans')",
        "print('[1, 2]')",
        SERVE + "serve(lambda content: [('', str(len(bytes(2_000_000_000))))])",
        SERVE + "serve(lambda content: [('', 'x' * 6_000_000)] * 2)",
    ],
    ids=["crash", "not JSON", "not text", "too much memory", "too much text"],
)
def test_whatever_happens_to_the_reader_the_program_carries_on(worker: Path, source: str) -> None:
    worker.write_text(source)

    with pytest.raises(UnreadablePagesError, match=UNUSABLE):
        read_pages(b"", "misbehaving")


def test_a_reader_that_hangs_is_stopped(worker: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    worker.write_text("import time; time.sleep(60)")
    monkeypatch.setattr(page_reader, "SECONDS", 0.2)
    started = time.monotonic()

    with pytest.raises(UnreadablePagesError, match=r"it took longer than 0\.2 seconds"):
        read_pages(b"", "misbehaving")
    assert time.monotonic() - started < 10


def test_what_the_reader_says_about_a_failure_is_never_shown(worker: Path) -> None:
    worker.write_text("raise ValueError('The code is 7741')")

    with pytest.raises(UnreadablePagesError) as caught:
        read_pages(b"", "misbehaving")
    assert "7741" not in str(caught.value)


def test_text_is_tidied(worker: Path) -> None:
    text = r"mean\ufffesquared\r\nerror\x00\x1b[2J\rhalf \ud835 a\tpair"
    worker.write_text(f"{SERVE}serve(lambda content: [('Page 1', '{text}')])")

    assert read_pages(b"", "misbehaving") == [
        ("Page 1", "mean-squared\nerror  [2J\nhalf ? a\tpair")
    ]


def test_a_file_in_the_current_folder_is_never_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "json.py").write_text("raise SystemExit(10)")
    monkeypatch.chdir(tmp_path)

    assert read_pages(make_pdf(["Safe"]), PDF) == [("Page 1", "Safe")]


def test_the_reader_never_sees_a_key(worker: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOSTED_API_KEY", "7741")
    worker.write_text(f"import os\n{SERVE}serve(lambda content: [('', str(dict(os.environ)))])")

    [(_, seen)] = read_pages(b"", "misbehaving")
    # It can see what it was given, so the key's absence means something.
    assert "PYTHONPATH" in seen
    assert "7741" not in seen


def test_ctrl_c_stops_the_program_and_never_blames_the_file(worker: Path) -> None:
    worker.write_text("import os, signal; os.kill(os.getpid(), signal.SIGINT)")

    with pytest.raises(KeyboardInterrupt):
        read_pages(b"", "misbehaving")


def test_one_damaged_page_does_not_lose_the_others() -> None:
    # The second page's entry in the list of pages points at nothing.
    content = make_pdf(["First", "Second", "Third"]).replace(b"6 0 R", b"99 0 R", 1)

    assert [text for _, text in read_pages(content, PDF)] == ["First", "", "Third"]


def test_the_hidden_source_of_a_formula_is_left_out() -> None:
    hidden = '<latexit sha1_base64="CEVN=">AAAHkHicfVVbb9MwFA7XQrk</latexit>'

    pages = read_pages(make_pdf([f"Loss {hidden}y = wx {hidden}for all x"]), PDF)

    assert pages == [("Page 1", "Loss y = wx for all x")]


def test_line_ends_and_split_words_are_tidied_in_headings_and_text(worker: Path) -> None:
    worker.write_text(SERVE + "serve(lambda content: [('Self\\ufffeattention\\r', 'a\\r\\nb')])")

    assert read_pages(b"", "misbehaving") == [("Self-attention\n", "a\nb")]


def test_a_page_of_a_pdf_is_drawn_at_one_size() -> None:
    content = make_pdf(["", "Pump pressure is 350 bar."])

    pages = [Image.open(io.BytesIO(draw_page(content, page))) for page in (1, 2)]

    # The longest side is fixed, because a page can claim to be any size.
    assert [page.size for page in pages] == [(1237, 1600)] * 2
    blank, written = (page.convert("L").getextrema() for page in pages)
    assert blank == (255, 255)
    assert written != blank


@pytest.mark.parametrize(("content", "page"), [(make_pdf(["x"]), 2), (b"not a PDF", 1)])
def test_a_page_that_cannot_be_drawn_says_so(content: bytes, page: int) -> None:
    with pytest.raises(UnreadablePagesError):
        draw_page(content, page)
