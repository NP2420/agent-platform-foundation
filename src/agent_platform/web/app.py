"""The web page's server. It answers the same way as `agent ask`, and only for this computer.

Any website open in the browser can send requests here, so two things are checked:
- the address asked for, or a site could give its own name this computer's address and read the
  answers (DNS rebinding);
- where a question was sent from, or a site could make this computer answer its questions.
"""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent_platform.adapters.run_files import Mark
from agent_platform.application.ports import RunError
from agent_platform.asking import question_problem
from agent_platform.domain.answers import Answer
from agent_platform.domain.base import DomainModel
from agent_platform.domain.ids import InvalidIdError, RunId, parse_run_id

_FILES = {"/": "page.html", "/page.css": "page.css", "/page.js": "page.js"}
HOSTS = ("127.0.0.1", "localhost")
_HEADERS = {
    # Nothing in an answer or a document can load or run anything, even if it's shown wrongly.
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    # Answers can hold private notes, which the browser would otherwise keep on disk.
    "Cache-Control": "no-store",
}


class Question(DomainModel):
    question: str


class Reply(DomainModel):
    run_id: RunId
    answer: Answer
    # Why the run wasn't fully saved, if it wasn't.
    not_saved: str | None = None


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status)


async def _guard(request: Request, call_next: RequestResponseEndpoint) -> Response:
    # Browsers always say where a POST comes from, and a page can't change it.
    own = f"http://{request.headers.get('host')}"
    if request.method != "GET" and request.headers.get("origin") != own:
        response: Response = _error(403, "questions are only taken from this page")
    else:
        response = await call_next(request)
    response.headers.update(_HEADERS)
    return response


async def _unexpected(request: Request, exc: Exception) -> Response:
    # The guard is skipped here. The error itself is printed where the server runs.
    response = _error(500, "something went wrong; the terminal has the details")
    response.headers.update(_HEADERS)
    return response


async def _unreadable(request: Request, exc: RequestValidationError) -> Response:
    return _error(422, "that isn't something this page can send")


async def _unknown_run(request: Request, exc: InvalidIdError) -> Response:
    return _error(404, "there is no such run")


def create_app(
    answer: Callable[[str], Awaitable[Reply]],
    picture: Callable[[RunId, int], bytes | None],
    mark: Callable[[RunId, Mark], str | None],
) -> FastAPI:
    """`answer` raises RunError if there is no answer to show.

    `picture` draws the page that a run's passage came from, or gives None if it can't. `mark`
    saves what the person thought of an answer, or gives the reason if it can't.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # The model answers one question at a time, and a second would only use up its time limit.
    busy = asyncio.Lock()
    # Drawing a page can take a lot of memory.
    drawing = threading.Lock()
    # Two marks for one answer would write the same unfinished file.
    marking = threading.Lock()

    app.middleware("http")(_guard)
    # Added last, so it runs first.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS, www_redirect=False)

    app.exception_handler(Exception)(_unexpected)
    app.exception_handler(RequestValidationError)(_unreadable)
    app.exception_handler(InvalidIdError)(_unknown_run)

    @app.get("/")
    @app.get("/page.css")
    @app.get("/page.js")
    def page(request: Request) -> Response:
        return FileResponse(Path(__file__).with_name(_FILES[request.url.path]))

    # By run and passage number, never by file name, so nothing else can be asked for.
    @app.get("/source/{run_id}/{passage}")
    def source(run_id: str, passage: int) -> Response:
        wanted = parse_run_id(run_id)
        with drawing:
            drawn = picture(wanted, passage)
        if drawn is None:
            return _error(404, "there is no picture of this page")
        return Response(drawn, media_type="image/png")

    @app.post("/mark/{run_id}")
    def save_mark(run_id: str, sent: Mark) -> Response:
        wanted = parse_run_id(run_id)
        with marking:
            problem = mark(wanted, sent)
        if problem is not None:
            return _error(404, problem)
        return JSONResponse({})

    @app.post("/ask")
    async def ask(sent: Question) -> Response:
        if problem := question_problem(sent.question):
            return _error(422, problem)
        if busy.locked():
            return _error(409, "another question is still being answered")
        async with busy:
            try:
                reply = await answer(sent.question)
            except RunError as exc:
                return _error(502, str(exc))
        return JSONResponse(reply.model_dump(mode="json"))

    return app
