import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from agent_platform.application.ports import (
    AnswerModel,
    ModelError,
    ModelReply,
    ModelUsage,
    NextSearch,
    SearchModel,
    UnusableReplyError,
)
from agent_platform.domain.answers import Draft
from agent_platform.domain.events import ModelDetails, Setting
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass
from agent_platform.models.ollama import (
    OPTIONS,
    OllamaModel,
    connect,
    is_this_computer,
    ollama_address,
)
from agent_platform.models.prompt import REPLY_SCHEMA, SEARCH_PROMPT, SEARCH_SCHEMA

PASSAGES = [
    # The page and hash are for people and programs. The model isn't shown either.
    Passage(
        file="new.md",
        heading="Limits",
        status=None,
        text="The limit is 350 bar.",
        page=7,
        content_hash="0" * 64,
    ),
    Passage(file="old.md", heading="Limits", status="Superseded by new.md", text="It is 300."),
]
DRAFT = {"quotes": [{"passage": 1, "text": "350 bar"}], "answered": True, "text": "350 bar."}

Handler = Callable[[httpx.Request], httpx.Response]


def serving(handler: Handler, shown: object = None) -> httpx.MockTransport:
    """A server that knows the model, and leaves every other request to the handler."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json=shown or {})
        return handler(request)

    return httpx.MockTransport(answer)


def draft(handler: Handler, base_url: str = "http://ollama") -> ModelReply:
    async def run() -> ModelReply:
        async with httpx.AsyncClient(base_url=base_url, transport=serving(handler)) as client:
            model: AnswerModel = OllamaModel(client, "small-model")
            return await model.draft("What is the limit?", PASSAGES)

    return asyncio.run(run())


def replying(content: object, **fields: object) -> Handler:
    text = content if isinstance(content, str) else json.dumps(content)
    return lambda _: httpx.Response(200, json={"message": {"content": text}, **fields})


def returning(status: int, text: str = "") -> Handler:
    return lambda _: httpx.Response(status, text=text)


def failing(error: Exception) -> Handler:
    def handler(_: httpx.Request) -> httpx.Response:
        raise error

    return handler


def test_a_reply_becomes_a_draft() -> None:
    assert draft(replying(DRAFT, done_reason="stop")).draft == Draft(
        answered=True, text="350 bar.", quotes=(Quote(passage=1, text="350 bar"),)
    )


def test_the_server_says_where_the_time_went() -> None:
    reply = draft(
        replying(
            DRAFT,
            load_duration=6_100_999_999,
            prompt_eval_count=1_904,
            prompt_eval_duration=2_249_000_000,
            eval_count=120,
            eval_duration=12_000_000_000,
        )
    )

    assert reply.usage == ModelUsage(
        load_ms=6_100, prompt_ms=2_249, prompt_tokens=1_904, answer_ms=12_000, answer_tokens=120
    )


def test_the_server_may_leave_the_times_out() -> None:
    assert draft(replying(DRAFT)).usage == ModelUsage()


def test_the_request_shows_the_model_numbered_passages_and_their_status() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        sent.append(json.loads(request.content))
        return replying(DRAFT)(request)

    draft(handler)

    assert sent[0]["model"] == "small-model"
    assert sent[0]["messages"][1]["content"] == (
        "Passages:\n\n"
        "[1] new.md > Limits\nThe limit is 350 bar.\n\n"
        "[2] old.md > Limits\nDocument status: Superseded by new.md\nIt is 300.\n\n"
        "Question: What is the limit?"
    )


def test_the_reply_format_asks_for_exactly_what_a_draft_holds() -> None:
    quote = REPLY_SCHEMA["properties"]["quotes"]["items"]

    assert (
        set(REPLY_SCHEMA["required"]) == set(REPLY_SCHEMA["properties"]) == set(Draft.model_fields)
    )
    assert set(quote["required"]) == set(quote["properties"]) == set(Quote.model_fields)


# How Ollama's own errors look: https://docs.ollama.com/api/errors
NO_MODEL = """{"error": "model 'small-model' not found"}"""


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (failing(httpx.ConnectError("refused")), "Can't reach Ollama at ollama$"),
        (failing(httpx.ReadTimeout("slow")), "too long"),
        (returning(404, NO_MODEL), "ollama pull small-model"),
        (returning(404, "404 page not found"), "server at ollama doesn't answer like Ollama"),
        (returning(500), "HTTP 500"),
        (returning(200, "not json"), "unexpected shape"),
        (replying('{"quotes": [', done_reason="length"), "ran out of room"),
        (replying("Sure! It is 350."), "requested format"),
        (replying(DRAFT | {"answered": "yes"}), "requested format"),
        (replying(DRAFT, eval_duration=-1), "unexpected shape"),
    ],
    ids=[
        *(
            "down",
            "slow",
            "no-model",
            "not-ollama",
            "error",
            "not-json",
            "cut-off",
            "prose",
            "wrong-type",
        ),
        "time-below-zero",
    ],
)
def test_every_failure_becomes_a_model_error(handler: Handler, message: str) -> None:
    with pytest.raises(ModelError, match=message):
        draft(handler)


@pytest.mark.parametrize(
    ("handler", "code", "error_class"),
    [
        (failing(httpx.ConnectError("refused")), "unreachable", ErrorClass.TRANSIENT),
        (failing(httpx.ReadTimeout("slow")), "timeout", ErrorClass.PROVIDER_TIMEOUT),
        (returning(404, NO_MODEL), "model_missing", ErrorClass.INVALID),
        (returning(404, '{"error": "model name is required"}'), "not_ollama", ErrorClass.INVALID),
        (returning(404, '{"error": "route to model not found"}'), "not_ollama", ErrorClass.INVALID),
        (returning(500), "server_error", ErrorClass.INTERNAL),
        (replying("Sure!"), "bad_reply", ErrorClass.INTERNAL),
        (replying("{", done_reason="length"), "answer_cut_off", ErrorClass.INTERNAL),
    ],
    ids=["down", "slow", "no-model", "half", "other-half", "error", "prose", "cut-off"],
)
def test_each_failure_has_a_code_to_save(
    handler: Handler, code: str, error_class: ErrorClass
) -> None:
    with pytest.raises(ModelError) as caught:
        draft(handler)

    assert (caught.value.code, caught.value.error_class) == (code, error_class)


def test_a_prompt_that_does_not_fit_is_refused_instead_of_cut() -> None:
    sent: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        why = "the prompt is longer than the context length currently available to the model"
        return httpx.Response(400, json={"error": why})

    with pytest.raises(ModelError, match="too much text for small-model") as caught:
        draft(handler)

    assert sent[0]["shift"] is False
    assert (caught.value.code, caught.value.error_class) == ("prompt_too_long", ErrorClass.INVALID)


def test_a_password_in_the_address_is_never_shown() -> None:
    handler = failing(httpx.ConnectError("refused"))

    with pytest.raises(ModelError) as caught:
        draft(handler, base_url="http://me:secret@ollama:1234")

    assert str(caught.value) == "Can't reach Ollama at ollama:1234"


def sent_to(name: str, shown: object, status: int = 200) -> tuple[list[str], ModelError | None]:
    """The requests made while asking this model twice, and the last error."""
    paths: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/api/show":
            return httpx.Response(status, json=shown)
        return replying(DRAFT)(request)

    async def run() -> ModelError | None:
        transport, error = httpx.MockTransport(answer), None
        async with httpx.AsyncClient(base_url="http://ollama", transport=transport) as client:
            model = OllamaModel(client, name)
            for _ in range(2):
                try:
                    await model.draft("What is the limit?", PASSAGES)
                except ModelError as exc:
                    error = exc
        return error

    return paths, asyncio.run(run())


@pytest.mark.parametrize(
    "name", ["gemma4:cloud", "gpt-oss:120b-cloud", "Gemma4:31B-Cloud ", "gemma4: cloud"]
)
def test_a_cloud_model_is_refused_by_its_name(name: str) -> None:
    paths, error = sent_to(name, {})

    assert paths == []
    assert error is not None
    assert (error.code, error.error_class) == ("cloud_model", ErrorClass.INVALID)
    assert "nothing was sent" in str(error)


def test_a_cloud_model_under_a_local_name_is_sent_no_text() -> None:
    paths, error = sent_to("my-model", {"remote_host": "https://ollama.com:443"})

    assert paths == ["/api/show"] * 2
    assert error is not None
    assert error.code == "cloud_model"


def test_nothing_is_sent_if_the_server_cannot_say_where_a_model_runs() -> None:
    paths, error = sent_to("my-model", {"error": "busy"}, status=500)

    assert paths == ["/api/show"] * 2
    assert error is not None


@pytest.mark.parametrize("name", ["small-model", "cloud", "my-cloud", "host:5000/my-cloud"])
def test_a_local_model_is_looked_up_once(name: str) -> None:
    assert sent_to(name, {"details": {}}) == (["/api/show", "/api/chat", "/api/chat"], None)


@pytest.mark.parametrize(
    ("address", "here"),
    [
        ("http://127.0.0.1:11434", True),
        ("http://127.0.0.2", True),
        ("http://localhost:11434", True),
        ("http://[::1]:11434", True),
        ("http://localhost.:11434", True),
        ("http://0.0.0.0:11434", True),
        ("http://192.168.1.20:11434", False),
        ("https://ollama.com", False),
        ("http://localhost.example.com", False),
    ],
)
def test_an_address_on_this_computer_is_recognised(address: str, here: bool) -> None:
    assert is_this_computer(ollama_address(address)) is here


def details(name: str, version: str = '{"version": "0.40.18"}') -> ModelDetails:
    tags = {
        "models": [
            {"name": "other", "digest": "111"},
            {"name": "small-model:latest", "digest": "222"},
        ]
    }

    def answer(request: httpx.Request) -> httpx.Response:
        content = version if request.url.path == "/api/version" else json.dumps(tags)
        return httpx.Response(200, text=content)

    async def run() -> ModelDetails:
        transport = httpx.MockTransport(answer)
        async with httpx.AsyncClient(base_url="http://ollama", transport=transport) as client:
            return await OllamaModel(client, name).details()

    return asyncio.run(run())


@pytest.mark.parametrize("name", ["small-model", "small-model:latest"])
def test_the_details_say_exactly_what_will_answer(name: str) -> None:
    settings = tuple(Setting(name=name, value=value) for name, value in OPTIONS.items())

    assert details(name) == ModelDetails(digest="222", server_version="0.40.18", settings=settings)


def test_a_cloud_model_has_no_details() -> None:
    with pytest.raises(ModelError, match="nothing was sent"):
        details("gemma4:cloud")


def test_a_model_that_was_never_pulled_has_no_details() -> None:
    with pytest.raises(ModelError, match="ollama pull missing"):
        details("missing")


@pytest.mark.parametrize("version", ["{}", '{"version": ""}'], ids=["none", "empty"])
def test_a_server_without_a_version_is_an_error(version: str) -> None:
    with pytest.raises(ModelError, match="unexpected shape"):
        details("other", version)


@pytest.mark.parametrize("text", ["http://127.0.0.1:11434", "https://me:secret@ollama.example/api"])
def test_a_good_address_is_kept(text: str) -> None:
    assert ollama_address(text) == httpx.URL(text)


@pytest.mark.parametrize(
    "text",
    [
        *("", "127.0.0.1:11434", "localhost:11434", "ftp://ollama", "http://", "http://[::1"),
        *("http://me:secret@ollama:port", "http://me:secret@ollama:99999", "http://ollama:-1"),
        *("http://ollama?key=secret", "http://ollama#secret", "http://me:12/secret@ollama"),
        *("http://xn--a", "http://ollama/\udcff"),
    ],
)
def test_a_wrong_address_is_refused_without_repeating_it(text: str) -> None:
    with pytest.raises(ValueError, match="an Ollama address looks like") as caught:
        ollama_address(text)

    assert str(caught.value) == "an Ollama address looks like http://127.0.0.1:11434"


def test_an_address_from_a_windows_file_works() -> None:
    assert ollama_address("http://127.0.0.1:11434\r") == httpx.URL("http://127.0.0.1:11434")


def test_the_connection_waits_a_while_and_uses_no_proxy() -> None:
    client = connect(ollama_address("http://ollama"))

    assert client.timeout == httpx.Timeout(180)
    assert client.trust_env is False


def next_search(handler: Handler) -> NextSearch:
    async def run() -> NextSearch:
        async with httpx.AsyncClient(
            base_url="http://ollama", transport=serving(handler)
        ) as client:
            model: SearchModel = OllamaModel(client, "small-model")
            return await model.next_search("What is the limit?", ["limit", "bar"], PASSAGES)

    return asyncio.run(run())


def deciding(again: object, query: object) -> Handler:
    return replying({"missing": "", "search_again": again, "query": query}, eval_count=30)


@pytest.mark.parametrize(
    ("again", "said", "query"),
    [(True, " pump\n\nlimit\n", "pump limit"), (False, "", None), (False, "pump limit", None)],
    ids=["more", "enough", "enough-with-words"],
)
def test_the_model_says_what_to_search_for_next(again: bool, said: str, query: str | None) -> None:
    assert next_search(deciding(again, said)) == NextSearch(
        query=query, usage=ModelUsage(answer_tokens=30)
    )


@pytest.mark.parametrize(
    "handler",
    [
        deciding(True, "  "),
        deciding(True, "word " * 200),
        deciding(True, "pump\x1b[2J"),
        deciding(True, "\u200b"),
        deciding(None, "limit"),
        replying("Let me search."),
        replying('{"missing": "the', done_reason="length"),
    ],
    ids=[
        "no-words",
        "too-many-words",
        "control-codes",
        "invisible",
        "undecided",
        "prose",
        "cut-off",
    ],
)
def test_a_reply_that_decides_nothing_is_unusable(handler: Handler) -> None:
    with pytest.raises(UnusableReplyError):
        next_search(handler)


def test_a_failed_call_is_not_an_unusable_reply() -> None:
    with pytest.raises(ModelError) as caught:
        next_search(returning(500))

    assert not isinstance(caught.value, UnusableReplyError)


def test_the_search_request_shows_the_question_the_searches_and_the_passages() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return deciding(False, "")(request)

    next_search(handler)

    [request] = sent
    assert request["format"] == SEARCH_SCHEMA
    assert request["options"]["num_predict"] == 300
    assert request["messages"][0]["content"] == SEARCH_PROMPT
    assert request["messages"][1]["content"] == (
        "Passages:\n\nnew.md > Limits\nThe limit is 350 bar.\n\nold.md > Limits\nIt is 300.\n\n"
        "Searches so far:\n- limit\n- bar\n\nQuestion: What is the limit?"
    )


class Form(BaseModel):
    right: bool


def fill_in(handler: Handler) -> Form:
    async def run() -> Form:
        async with httpx.AsyncClient(
            base_url="http://ollama", transport=serving(handler)
        ) as client:
            return await OllamaModel(client, "m").fill_in("S", "U", {"type": "object"}, Form)

    return asyncio.run(run())


def test_another_form_can_be_filled_in() -> None:
    sent: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": '{"right": true}'}})

    assert fill_in(handler) == Form(right=True)
    assert sent[0]["format"] == {"type": "object"}
    assert [each["content"] for each in sent[0]["messages"]] == ["S", "U"]


@pytest.mark.parametrize(
    ("handler", "code"),
    [
        (replying({"right": True}, done_reason="length"), "answer_cut_off"),
        (replying({"left": True}), "bad_reply"),
    ],
    ids=["cut-off", "wrong-form"],
)
def test_a_form_that_cannot_be_used_is_an_error(handler: Handler, code: str) -> None:
    with pytest.raises(ModelError) as caught:
        fill_in(handler)

    assert caught.value.code == code
