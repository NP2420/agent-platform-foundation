import asyncio
import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from agent_platform.application.ports import DescribedModel, ModelError, ModelReply, ModelUsage
from agent_platform.application.recording import TIME_LIMIT
from agent_platform.domain.answers import Draft
from agent_platform.domain.events import ModelDetails, Setting
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass
from agent_platform.models import hosted
from agent_platform.models.hosted import (
    ADDRESS,
    OPTIONS,
    SECONDS,
    TRIES,
    HostedModel,
    connect_hosted,
    hosted_key,
)
from agent_platform.models.prompt import REPLY_SCHEMA, SYSTEM_PROMPT, user_message

KEY = "sk-very-secret"
PASSAGES = [Passage(file="new.md", heading="Limits", status=None, text="The limit is 350 bar.")]
DRAFT = {"quotes": [{"passage": 1, "text": "350 bar"}], "answered": True, "text": "350 bar."}


def body(content: object, finish_reason: str = "stop", **fields: object) -> dict[str, Any]:
    """A reply, as https://docs.rcac.purdue.edu/userguides/genaistudio/api/ shows it."""
    text = content if isinstance(content, str | None) else json.dumps(content)
    message = {"role": "assistant", "content": text}
    choice = {"index": 0, "message": message, "finish_reason": finish_reason}
    return {"id": "1", "object": "chat.completion", "choices": [choice], **fields}


GOOD = httpx.Response(200, json=body(DRAFT))
NULL = httpx.Response(200, text="null")
REDIRECT = httpx.Response(302, headers={"location": "https://elsewhere.example"})


class Server:
    """Gives these replies in turn, and keeps what it was sent and how long the waits were."""

    def __init__(self, *replies: httpx.Response | Exception) -> None:
        self._replies = iter(replies)
        self.requests: list[httpx.Request] = []
        self.waits: list[float] = []

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = next(self._replies)
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(reply.status_code, headers=reply.headers, content=reply.content)

    async def _wait(self, seconds: float) -> None:
        self.waits.append(seconds)

    def draft(self) -> ModelReply:
        async def run() -> ModelReply:
            async with connect_hosted(SecretStr(KEY)) as real:
                transport = httpx.MockTransport(self._answer)
                async with httpx.AsyncClient(
                    base_url=real.base_url, headers=real.headers, transport=transport
                ) as client:
                    model: DescribedModel = HostedModel(client, self._wait)
                    return await model.draft("What is the limit?", PASSAGES)

        return asyncio.run(run())


def test_a_reply_becomes_a_draft_with_its_token_counts() -> None:
    usage = {"prompt_tokens": 1_650, "completion_tokens": 185, "total_tokens": 1_835}
    reply = Server(httpx.Response(200, json=body(DRAFT, usage=usage))).draft()

    assert reply == ModelReply(
        draft=Draft(answered=True, text="350 bar.", quotes=(Quote(passage=1, text="350 bar"),)),
        usage=ModelUsage(prompt_tokens=1_650, answer_tokens=185),
    )


def test_the_request_is_the_one_that_was_measured() -> None:
    server = Server(GOOD)
    # It may leave the token counts out.
    assert server.draft().usage == ModelUsage()
    [request] = server.requests

    assert str(request.url) == f"{ADDRESS}/chat/completions"
    assert request.url.scheme == "https"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert json.loads(request.content) == {
        "model": "qwen3.8:27b",
        "stream": False,
        "temperature": 0,
        "seed": 42,
        "max_tokens": 1000,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message("What is the limit?", PASSAGES)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reply", "schema": REPLY_SCHEMA},
        },
        "chat_template_kwargs": {"enable_thinking": False},
    }


@pytest.mark.parametrize(
    "busy",
    [
        *(NULL, httpx.Response(429), httpx.Response(504)),
        *(httpx.ConnectError("no route"), httpx.ConnectTimeout("no reply")),
    ],
    ids=["null", "429", "504", "unreachable", "no-connection"],
)
def test_a_busy_server_is_asked_again_after_growing_waits(
    monkeypatch: pytest.MonkeyPatch, busy: httpx.Response | Exception
) -> None:
    def longest(low: float, high: float) -> float:
        assert low == 0
        return high

    monkeypatch.setattr("random.uniform", longest)
    server = Server(busy, busy, GOOD)

    assert server.draft().draft.text == "350 bar."
    assert server.waits == [5, 10]


@pytest.mark.parametrize("status", [429, 503])
def test_the_server_can_say_how_long_to_wait(status: int) -> None:
    server = Server(httpx.Response(status, headers={"retry-after": "7"}), GOOD)
    server.draft()

    assert server.waits == [7]


def test_a_wait_past_the_limit_is_not_started() -> None:
    server = Server(httpx.Response(429, headers={"retry-after": "60"}))

    with pytest.raises(ModelError, match="too many requests"):
        server.draft()
    assert server.waits == []


def test_a_wait_given_as_a_date_is_ignored() -> None:
    date = {"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}
    server = Server(httpx.Response(429, headers=date), GOOD)
    server.draft()

    assert server.waits[0] <= 5


@pytest.mark.parametrize(
    ("reply", "code", "kind"),
    [
        (NULL, "rate_limited", ErrorClass.TRANSIENT),
        (httpx.Response(429), "rate_limited", ErrorClass.TRANSIENT),
        (httpx.Response(504), "server_error", ErrorClass.TRANSIENT),
        (httpx.ConnectError(KEY), "unreachable", ErrorClass.TRANSIENT),
    ],
    ids=["null", "429", "504", "unreachable"],
)
def test_it_gives_up_after_a_few_tries(
    reply: httpx.Response | Exception, code: str, kind: ErrorClass
) -> None:
    server = Server(*[reply] * (TRIES + 1))

    with pytest.raises(ModelError) as error:
        server.draft()
    assert (error.value.code, error.value.error_class) == (code, kind)
    assert len(server.requests) == TRIES
    assert KEY not in str(error.value)


@pytest.mark.parametrize(
    ("reply", "code", "kind"),
    [
        (httpx.Response(401, text=KEY), "key_refused", ErrorClass.UNAUTHORIZED),
        (httpx.Response(403), "key_refused", ErrorClass.UNAUTHORIZED),
        (httpx.Response(400, text=KEY), "request_refused", ErrorClass.INVALID),
        (REDIRECT, "request_refused", ErrorClass.INVALID),
        (httpx.ReadTimeout("slow"), "timeout", ErrorClass.PROVIDER_TIMEOUT),
        (httpx.Response(200, text="<html>"), "bad_reply", ErrorClass.INTERNAL),
        (httpx.Response(200, json={"choices": []}), "bad_reply", ErrorClass.INTERNAL),
        (httpx.Response(200, json=body("350 bar.")), "bad_reply", ErrorClass.INTERNAL),
        (httpx.Response(200, json=body(DRAFT, "length")), "answer_cut_off", ErrorClass.INTERNAL),
        (httpx.Response(200, json=body("")), "empty_reply", ErrorClass.INTERNAL),
        (httpx.Response(200, json=body(None)), "empty_reply", ErrorClass.INTERNAL),
    ],
    ids=[
        *("401", "403", "400", "redirect", "timeout", "not-json", "no-choices"),
        *("not-the-form", "cut-off", "empty", "no-content"),
    ],
)
def test_other_trouble_stops_at_once(
    reply: httpx.Response | Exception, code: str, kind: ErrorClass
) -> None:
    server = Server(reply)

    with pytest.raises(ModelError) as error:
        server.draft()
    assert (error.value.code, error.value.error_class) == (code, kind)
    assert len(server.requests) == 1
    assert KEY not in str(error.value)


def test_a_stuck_server_is_given_up_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hosted, "SECONDS", 0.05)

    async def stuck(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        return GOOD

    async def run() -> None:
        transport = httpx.MockTransport(stuck)
        async with httpx.AsyncClient(base_url=ADDRESS, transport=transport) as client:
            await HostedModel(client).draft("What is the limit?", PASSAGES)

    with pytest.raises(ModelError, match="took too long"):
        asyncio.run(run())


def test_it_leaves_the_run_time_to_read_the_folder() -> None:
    assert TIME_LIMIT - SECONDS >= 10


def test_the_details_leave_out_what_the_service_does_not_tell() -> None:
    async def run() -> ModelDetails:
        async with connect_hosted(SecretStr(KEY)) as client:
            return await HostedModel(client).details()

    settings = tuple(Setting(name=name, value=value) for name, value in OPTIONS.items())
    assert asyncio.run(run()) == ModelDetails(settings=settings)


def test_the_connection_ignores_proxies_and_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example")
    client = connect_hosted(SecretStr(KEY))

    assert not client.trust_env
    assert not client.follow_redirects
    assert KEY not in repr(client.headers)


def test_a_key_is_kept_without_the_line_end_it_was_copied_with() -> None:
    key = hosted_key(f" {KEY}\r\n")

    assert key.get_secret_value() == KEY
    assert KEY not in repr(key)


@pytest.mark.parametrize("text", ["", " \n", "sk-sécret", "sk secret", "sk\nsecret"])
def test_a_wrong_key_is_refused_without_repeating_it(text: str) -> None:
    with pytest.raises(ValueError, match="key") as error:
        hosted_key(text)
    assert not text.strip() or text not in str(error.value)
