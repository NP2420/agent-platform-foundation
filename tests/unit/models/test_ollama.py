import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from agent_platform.application.ports import AnswerModel, ModelError, ModelReply, ModelUsage
from agent_platform.domain.answers import Draft
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass
from agent_platform.models.ollama import OllamaModel
from agent_platform.models.prompt import REPLY_SCHEMA

PASSAGES = [
    Passage(file="new.md", heading="Limits", status=None, text="The limit is 350 bar."),
    Passage(file="old.md", heading="Limits", status="Superseded by new.md", text="It is 300."),
]
DRAFT = {"quotes": [{"passage": 1, "text": "350 bar"}], "answered": True, "text": "350 bar."}

Handler = Callable[[httpx.Request], httpx.Response]


def draft(handler: Handler, base_url: str = "http://ollama") -> ModelReply:
    async def run() -> ModelReply:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(base_url=base_url, transport=transport) as client:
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


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (failing(httpx.ConnectError("refused")), "Can't reach Ollama at ollama$"),
        (failing(httpx.ReadTimeout("slow")), "too long"),
        (returning(404), "ollama pull small-model"),
        (returning(500), "HTTP 500"),
        (returning(200, "not json"), "unexpected shape"),
        (replying('{"quotes": [', done_reason="length"), "ran out of room"),
        (replying("Sure! It is 350."), "requested format"),
        (replying(DRAFT | {"answered": "yes"}), "requested format"),
        (replying(DRAFT, eval_duration=-1), "unexpected shape"),
    ],
    ids=[
        *("down", "slow", "no-model", "error", "not-json", "cut-off", "prose", "wrong-type"),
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
        (returning(404), "model_missing", ErrorClass.INVALID),
        (returning(500), "server_error", ErrorClass.INTERNAL),
        (replying("Sure!"), "bad_reply", ErrorClass.INTERNAL),
        (replying("{", done_reason="length"), "answer_cut_off", ErrorClass.INTERNAL),
    ],
    ids=["down", "slow", "no-model", "error", "prose", "cut-off"],
)
def test_each_failure_has_a_code_to_save(
    handler: Handler, code: str, error_class: ErrorClass
) -> None:
    with pytest.raises(ModelError) as caught:
        draft(handler)

    assert (caught.value.code, caught.value.error_class) == (code, error_class)


def test_a_password_in_the_address_is_never_shown() -> None:
    handler = failing(httpx.ConnectError("refused"))

    with pytest.raises(ModelError) as caught:
        draft(handler, base_url="http://me:secret@ollama:1234")

    assert str(caught.value) == "Can't reach Ollama at ollama:1234"


def digest(name: str) -> str:
    tags = {
        "models": [
            {"name": "other", "digest": "111"},
            {"name": "small-model:latest", "digest": "222"},
        ]
    }

    async def run() -> str:
        transport = httpx.MockTransport(lambda _: httpx.Response(200, json=tags))
        async with httpx.AsyncClient(base_url="http://ollama", transport=transport) as client:
            return await OllamaModel(client, name).digest()

    return asyncio.run(run())


@pytest.mark.parametrize("name", ["small-model", "small-model:latest"])
def test_the_digest_identifies_the_weights(name: str) -> None:
    assert digest(name) == "222"


def test_a_model_that_was_never_pulled_has_no_digest() -> None:
    with pytest.raises(ModelError, match="ollama pull missing"):
        digest("missing")
