import hashlib
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
import pytest
import typer
from pydantic import ValidationError

from agent_platform.evals import fetch as fetching
from agent_platform.evals.fetch import Document, Fetched, Manifest, fetch, load_manifest

SLIDES = b"%PDF slides"


def document(**changes: str) -> Document:
    fields = {
        "file": "week3.pdf",
        "title": "Week 3",
        "author": "A. Lecturer",
        "licence": "CC-BY-4.0",
        "licence_seen_at": "https://example.org",
        "retrieved": date(2026, 12, 29),
        "url": "https://example.org/week3.pdf",
        "sha256": hashlib.sha256(SLIDES).hexdigest(),
    }
    return Document.model_validate(fields | changes)


def server(answer: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(answer))


def sends(content: bytes) -> httpx.Client:
    return server(lambda _: httpx.Response(200, content=content))


def never() -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        pytest.fail(f"asked for {request.url}")

    return server(answer)


def test_a_missing_file_is_downloaded_once(tmp_path: Path) -> None:
    manifest = Manifest(documents=(document(),))
    folder = tmp_path / "corpus" / "files"

    assert fetch(manifest, folder, sends(SLIDES)) == Fetched(files=("week3.pdf",))
    assert (folder / "week3.pdf").read_bytes() == SLIDES
    assert fetch(manifest, folder, never()) == Fetched()


def test_a_file_that_was_changed_is_downloaded_again(tmp_path: Path) -> None:
    (tmp_path / "week3.pdf").write_bytes(b"edited")

    assert fetch(Manifest(documents=(document(),)), tmp_path, sends(SLIDES)) == Fetched(
        files=("week3.pdf",)
    )
    assert (tmp_path / "week3.pdf").read_bytes() == SLIDES


@pytest.mark.parametrize(
    ("status", "why"),
    [
        (200, "it isn't the file the manifest describes"),
        (302, "the server answered 302"),
        (404, "the server answered 404"),
    ],
)
def test_nothing_is_saved_unless_it_is_the_right_file(
    tmp_path: Path, status: int, why: str
) -> None:
    answer = httpx.Response(status, headers={"location": "https://example.org/x"}, content=b"other")

    fetched = fetch(Manifest(documents=(document(),)), tmp_path, server(lambda _: answer))

    assert fetched == Fetched(problems=(f"week3.pdf: {why}",))
    assert list(tmp_path.iterdir()) == []


def test_one_bad_file_does_not_stop_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404 if request.url.path == "/gone.pdf" else 200, content=SLIDES)

    prepared = server(answer)

    def client(*, follow_redirects: bool, timeout: float) -> httpx.Client:
        assert not follow_redirects
        assert timeout
        return prepared

    def listed(_: Path) -> Manifest:
        return manifest

    gone = document(file="gone.pdf", url="https://example.org/gone.pdf")
    manifest = Manifest(documents=(gone, document()))
    monkeypatch.setattr(fetching, "load_manifest", listed)
    monkeypatch.setattr(fetching.httpx, "Client", client)

    with pytest.raises(typer.Exit) as stopped:
        fetching.main(folder=tmp_path)
    assert stopped.value.exit_code == 1
    shown = capsys.readouterr()
    assert shown.out == f"Downloaded 1 files to {tmp_path}; 0 were already there.\n"
    assert shown.err == "Error: gone.pdf: the server answered 404\n"
    assert [path.name for path in tmp_path.iterdir()] == ["week3.pdf"]


def test_a_lost_connection_names_the_file(tmp_path: Path) -> None:
    def drop(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    fetched = fetch(Manifest(documents=(document(),)), tmp_path, server(drop))

    assert fetched.problems == ("week3.pdf: ConnectError",)


def test_an_address_that_makes_no_sense_names_the_file(tmp_path: Path) -> None:
    broken = document(url="https://example.org:99999x/week3.pdf")

    assert fetch(Manifest(documents=(broken,)), tmp_path, never()).problems == (
        "week3.pdf: InvalidURL",
    )


def test_a_file_that_is_half_written_is_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(path: Path, content: bytes) -> None:
        with path.open("wb") as file:
            file.write(content[:3])
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", full)

    with pytest.raises(OSError, match="disk full"):
        fetch(Manifest(documents=(document(),)), tmp_path, sends(SLIDES))
    assert [path.name for path in tmp_path.iterdir()] == [".week3.pdf.partial"]


def test_an_endless_file_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetching, "MAX_BYTES", 10)

    fetched = fetch(Manifest(documents=(document(),)), tmp_path, sends(SLIDES))

    assert fetched.problems == ("week3.pdf: it's larger than 10 bytes",)


@pytest.mark.parametrize(
    "changes",
    [
        {"file": "../week3.pdf"},
        {"file": ".hidden.pdf"},
        {"file": "run.py"},
        {"url": "http://example.org/week3.pdf"},
        {"licence": ""},
        {"sha256": "abc"},
    ],
)
def test_a_careless_entry_is_refused(changes: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        document(**changes)


def test_two_files_cannot_share_a_name() -> None:
    with pytest.raises(ValidationError, match="same file name"):
        Manifest(documents=(document(), document()))


def test_the_real_manifest_is_valid_and_links_to_fixed_commits() -> None:
    manifest = load_manifest(Path(__file__).parents[3] / "corpus" / "manifest.toml")

    for entry in manifest.documents:
        assert any(len(part) == 40 for part in entry.url.split("/")), entry.file
