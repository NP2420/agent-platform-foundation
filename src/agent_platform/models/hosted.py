"""Gets a drafted answer from a model at Purdue's GenAI Studio. The passages are sent there."""

from collections.abc import Sequence
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

from agent_platform.application.ports import ModelError, ModelReply, ModelUsage
from agent_platform.domain.answers import Draft
from agent_platform.domain.events import Count, ModelDetails, Setting
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass
from agent_platform.models.prompt import REPLY_SCHEMA, SYSTEM_PROMPT, user_message

# Not a setting: documents and the key only ever go here.
ADDRESS = "https://genai.rcac.purdue.edu/api"
MODEL = "qwen3.8:27b"
OPTIONS: dict[str, int] = {"temperature": 0, "seed": 42, "max_tokens": 1000}

# It ends before a run's own limit, which is 60 seconds.
SECONDS = 50.0


class _Message(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Usage(BaseModel):
    prompt_tokens: Count | None = None
    completion_tokens: Count | None = None


class _Reply(BaseModel):
    choices: Annotated[list[_Choice], Field(min_length=1)]
    usage: _Usage | None = None


def connect_hosted(key: SecretStr) -> httpx.AsyncClient:
    # Proxy settings are ignored and redirects aren't followed, so nothing goes anywhere else.
    return httpx.AsyncClient(
        base_url=ADDRESS,
        headers={"Authorization": f"Bearer {key.get_secret_value()}"},
        timeout=SECONDS,
        trust_env=False,
        follow_redirects=False,
    )


def _checked(response: httpx.Response) -> _Reply:
    status = response.status_code
    if status in (401, 403):
        raise ModelError(
            "Purdue refused the key in HOSTED_API_KEY", "key_refused", ErrorClass.UNAUTHORIZED
        )
    # Asked too often, it can also send "null" as if all were well:
    # https://docs.rcac.purdue.edu/userguides/genaistudio/api/
    if status == 429 or (status == 200 and response.content.strip() == b"null"):
        raise ModelError(
            "Purdue is getting too many requests; try again in a minute",
            "rate_limited",
            ErrorClass.TRANSIENT,
        )
    if status >= 500:
        raise ModelError(
            f"Purdue's server returned HTTP {status}; it may be busy or down",
            "server_error",
            ErrorClass.TRANSIENT,
        )
    if status != 200:
        raise ModelError(
            f"Purdue didn't accept the request (HTTP {status})",
            "request_refused",
            ErrorClass.INVALID,
        )
    try:
        return _Reply.model_validate_json(response.content)
    except ValidationError as exc:
        raise ModelError("Purdue's reply had an unexpected shape", "bad_reply") from exc


class HostedModel:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def details(self) -> ModelDetails:
        # The server doesn't say which weights or which version it runs.
        settings = tuple(Setting(name=name, value=value) for name, value in OPTIONS.items())
        return ModelDetails(settings=settings)

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        request: dict[str, Any] = {
            "model": MODEL,
            "stream": False,
            **OPTIONS,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message(question, passages)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": REPLY_SCHEMA},
            },
            # It was measured answering straight away, without a stretch of reasoning first.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        return _read(await self._ask(request))

    async def _ask(self, request: dict[str, Any]) -> _Reply:
        try:
            response = await self._client.post("/chat/completions", json=request)
        except httpx.TimeoutException as exc:
            raise ModelError(
                "Purdue took too long to reply", "timeout", ErrorClass.PROVIDER_TIMEOUT
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelError(
                "Can't reach Purdue's GenAI Studio", "unreachable", ErrorClass.TRANSIENT
            ) from exc
        return _checked(response)


def _read(reply: _Reply) -> ModelReply:
    choice = reply.choices[0]
    if choice.finish_reason == "length":
        raise ModelError(f"{MODEL} ran out of room before finishing its answer", "answer_cut_off")
    text = choice.message.content or ""
    if not text.strip():
        raise ModelError(f"{MODEL} sent back nothing; ask again", "empty_reply")
    try:
        draft = Draft.model_validate_json(text)
    except ValidationError as exc:
        raise ModelError(f"{MODEL} didn't reply in the requested format", "bad_reply") from exc
    used = reply.usage or _Usage()
    usage = ModelUsage(prompt_tokens=used.prompt_tokens, answer_tokens=used.completion_tokens)
    return ModelReply(draft=draft, usage=usage)
