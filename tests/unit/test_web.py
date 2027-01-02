import asyncio
import json
import re
import threading
import time
from collections.abc import Awaitable, Callable

import httpx
import pytest
from fakes import SequentialIds

from agent_platform.adapters.run_files import Mark
from agent_platform.application.ports import ModelError
from agent_platform.asking import MAX_QUESTION
from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.domain.ids import RunId
from agent_platform.web.app import Reply, create_app

HOME = "http://localhost:8000"
ANSWER = Answer(status=AnswerStatus.ANSWERED, text="350 bar.", quotes=(), passages=())
REPLY = Reply(run_id=RunId(SequentialIds().new_id()), answer=ANSWER)


async def fine(question: str) -> Reply:
    return REPLY


async def never(question: str) -> Reply:
    raise AssertionError("this question should have been refused")


def no_picture(run_id: RunId, passage: int) -> bytes | None:
    return None


def no_mark(run_id: RunId, mark: Mark) -> str | None:
    return "the disk is full"


def ask(
    answer: Callable[[str], Awaitable[Reply]],
    question: object = "What is the limit?",
    base: str = HOME,
    origin: str | None = HOME,
) -> httpx.Response:
    async def run() -> httpx.Response:
        transport = httpx.ASGITransport(
            create_app(answer, no_picture, no_mark), raise_app_exceptions=False
        )
        async with httpx.AsyncClient(transport=transport, base_url=base) as client:
            headers = {"content-type": "application/json"}
            if origin is not None:
                headers["origin"] = origin
            # Not json=, which can't send half of a character pair.
            sent = json.dumps({"question": question})
            return await client.post("/ask", content=sent, headers=headers)

    return asyncio.run(run())


@pytest.mark.parametrize("home", [HOME, "http://127.0.0.1:9000"])
def test_a_question_gets_the_answer_and_its_run(home: str) -> None:
    reply = ask(fine, base=home, origin=home)

    assert reply.status_code == 200
    assert Reply.model_validate_json(reply.content) == REPLY


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example", "http://localhost:3000", "https://localhost:8000", "null", None],
)
def test_a_question_from_another_site_is_refused(origin: str | None) -> None:
    assert ask(never, origin=origin).status_code == 403


@pytest.mark.parametrize("name", ["evil.example", "localhost.evil.example", "192.168.1.5"])
def test_a_site_that_borrows_this_address_is_refused(name: str) -> None:
    """The site's own name is all that gives away DNS rebinding. Its origin matches."""
    base = f"http://{name}:8000"

    assert ask(never, base=base, origin=base).status_code == 400


@pytest.mark.parametrize("question", ["", "  ", "x" * (MAX_QUESTION + 1), "\ud800", 5, None])
def test_what_cannot_be_asked_is_refused_with_a_reason(question: object) -> None:
    reply = ask(never, question)

    assert reply.status_code == 422
    assert reply.json()["error"]


def test_a_failure_is_explained() -> None:
    async def fail(question: str) -> Reply:
        raise ModelError("Can't reach Ollama")

    reply = ask(fail)

    assert (reply.status_code, reply.json()) == (502, {"error": "Can't reach Ollama"})


def test_an_unexpected_error_says_nothing_of_the_documents() -> None:
    async def crash(question: str) -> Reply:
        raise RuntimeError("The limit is 350 bar.")

    reply = ask(crash)

    assert reply.status_code == 500
    assert "350" not in reply.json()["error"]
    assert reply.headers["cache-control"] == "no-store"


def test_every_reply_tells_the_browser_to_run_and_keep_nothing() -> None:
    for reply in (ask(fine), ask(never, origin=None), ask(never, "")):
        assert reply.headers["content-security-policy"].startswith("default-src 'none'")
        assert "unsafe" not in reply.headers["content-security-policy"]
        assert reply.headers["cache-control"] == "no-store"


def test_one_question_is_answered_at_a_time() -> None:
    async def run() -> tuple[int, int, int]:
        started, finish = asyncio.Event(), asyncio.Event()

        async def slow(question: str) -> Reply:
            started.set()
            await finish.wait()
            return REPLY

        transport = httpx.ASGITransport(create_app(slow, no_picture, no_mark))
        async with httpx.AsyncClient(transport=transport, base_url=HOME) as client:

            async def post() -> int:
                sent = {"question": "What is the limit?"}
                reply = await client.post("/ask", json=sent, headers={"origin": HOME})
                return reply.status_code

            first = asyncio.create_task(post())
            await started.wait()
            second = await post()
            finish.set()
            return await first, second, await post()

    assert asyncio.run(run()) == (200, 409, 200)


def get(path: str, picture: Callable[[RunId, int], bytes | None] = no_picture) -> httpx.Response:
    async def run() -> httpx.Response:
        transport = httpx.ASGITransport(create_app(never, picture, no_mark))
        async with httpx.AsyncClient(transport=transport, base_url=HOME) as client:
            return await client.get(path)

    return asyncio.run(run())


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_framework_adds_no_pages_of_its_own(path: str) -> None:
    assert get(path).status_code == 404


def test_the_page_loads_only_files_that_the_server_has() -> None:
    page = get("/")
    asked_for = re.findall(r'(?:src|href)="([^"]*)"', page.text)

    assert page.headers["content-type"].startswith("text/html")
    assert asked_for == ["/page.css", "/page.js"]
    assert [get(path).status_code for path in asked_for] == [200, 200]


def test_text_is_never_added_to_the_page_as_html() -> None:
    script, page = get("/page.js").text, get("/").text.lower()

    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", script)
    # The browser refuses code or styles inside the page itself, so any there would do nothing.
    assert "<script>" not in page
    assert "<style" not in page
    assert not re.search(r"\s(style|on\w+)\s*=", page)


def test_a_screen_reader_is_not_told_every_second() -> None:
    statuses = re.findall(r'<(?:span|p) id="(\w+)" role="status"></', get("/").text)

    # What is inside one of these is read out each time it changes.
    assert statuses == ["state", "marked"]
    # One that is hidden, as show() does with an empty one, may not be read out when it returns.
    script = get("/page.js").text
    assert not re.search(r'show\("(state|marked)"', script)
    assert re.findall(r'const tick = .*?find\("(\w+)"\)', script) == ["seconds"]


def _brightness(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def test_the_outline_of_a_box_can_be_seen() -> None:
    """WCAG 2.2 asks for a contrast of 3 to 1: https://www.w3.org/TR/WCAG22/#non-text-contrast."""
    css = get("/page.css").text
    found = re.findall(r"--(\w+): light-dark\((#\w{6}), (#\w{6})\)", css)
    colours = {name: (light, dark) for name, light, dark in found}

    assert re.search(r"textarea, input, button \{[^}]*border: 1px solid var\(--edge\)", css)
    for around in ("paper", "card"):
        for edge, behind in zip(colours["edge"], colours[around], strict=True):
            dark, light = sorted(map(_brightness, (edge, behind)))
            assert (light + 0.05) / (dark + 0.05) >= 3


def test_a_page_is_asked_for_by_run_and_passage() -> None:
    asked: list[tuple[RunId, int]] = []

    def picture(run_id: RunId, passage: int) -> bytes:
        asked.append((run_id, passage))
        return b"PNG"

    reply = get(f"/source/{REPLY.run_id}/2", picture)

    assert (reply.content, reply.headers["content-type"]) == (b"PNG", "image/png")
    assert asked == [(REPLY.run_id, 2)]


@pytest.mark.parametrize(
    "path", ["not-a-run/1", f"{REPLY.run_id}/x", "..%2f..%2f.env/1", f"{REPLY.run_id}/1"]
)
def test_a_page_without_a_picture_is_an_ordinary_answer(path: str) -> None:
    assert get(f"/source/{path}").status_code in (404, 422)


def post_marks(
    save: Callable[[RunId, Mark], str | None], path: str, *sent: object, origin: str = HOME
) -> list[httpx.Response]:
    """Sends them all at once."""

    async def run() -> list[httpx.Response]:
        transport = httpx.ASGITransport(create_app(never, no_picture, save))
        async with httpx.AsyncClient(transport=transport, base_url=HOME) as client:
            headers = {"origin": origin}
            return await asyncio.gather(
                *(client.post(path, json=each, headers=headers) for each in sent)
            )

    return asyncio.run(run())


def mark(path: str, sent: object, origin: str = HOME) -> tuple[int, list[tuple[RunId, Mark]]]:
    kept: list[tuple[RunId, Mark]] = []

    def keep(run_id: RunId, given: Mark) -> str | None:
        kept.append((run_id, given))
        return None

    [reply] = post_marks(keep, path, sent, origin=origin)
    return reply.status_code, kept


def test_an_answer_can_be_marked() -> None:
    sent = {"good": False, "note": "It's 351."}

    assert mark(f"/mark/{REPLY.run_id}", sent) == (
        200,
        [(REPLY.run_id, Mark(good=False, note="It's 351."))],
    )


def test_a_mark_that_cannot_be_used_is_refused() -> None:
    good = {"good": True}

    assert mark("/mark/not-a-run", good) == (404, [])
    assert mark(f"/mark/{REPLY.run_id}", {"good": "maybe"}) == (422, [])
    assert mark(f"/mark/{REPLY.run_id}", {"good": True, "note": "x" * 2_001}) == (422, [])
    assert mark(f"/mark/{REPLY.run_id}", good, origin="https://evil.example") == (403, [])


def test_a_mark_that_was_not_saved_says_why() -> None:
    [reply] = post_marks(no_mark, f"/mark/{REPLY.run_id}", {"good": True})

    assert (reply.status_code, reply.json()) == (404, {"error": "the disk is full"})


def test_one_mark_is_saved_at_a_time() -> None:
    saving = threading.Lock()
    overlapped: list[bool] = []

    def save(run_id: RunId, given: Mark) -> str | None:
        free = saving.acquire(blocking=False)
        overlapped.append(not free)
        time.sleep(0.05)
        if free:
            saving.release()
        return None

    post_marks(save, f"/mark/{REPLY.run_id}", {"good": True}, {"good": False}, {"good": True})

    assert overlapped == [False] * 3
