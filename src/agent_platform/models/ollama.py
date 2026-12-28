"""Gets a drafted answer from a model served by Ollama."""

from collections.abc import Sequence
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from agent_platform.application.ports import ModelError, ModelReply, ModelUsage
from agent_platform.domain.answers import Draft
from agent_platform.domain.events import Count
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass
from agent_platform.models.prompt import REPLY_SCHEMA, SYSTEM_PROMPT, user_message

# Fixed sampling, so the same question gives the same answer.
OPTIONS: dict[str, int] = {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 1000}


class _Message(BaseModel):
    content: str


# About 11 days, the longest time an event can hold.
_Nanoseconds = Annotated[int, Field(ge=0, le=10**15)]


class _Reply(BaseModel):
    message: _Message
    done_reason: str | None = None
    load_duration: _Nanoseconds | None = None
    prompt_eval_duration: _Nanoseconds | None = None
    prompt_eval_count: Count | None = None
    eval_duration: _Nanoseconds | None = None
    eval_count: Count | None = None


class _Tag(BaseModel):
    name: str
    digest: str


class _Tags(BaseModel):
    models: list[_Tag]


def _ms(nanoseconds: int | None) -> int | None:
    return None if nanoseconds is None else nanoseconds // 1_000_000


class OllamaModel:
    def __init__(self, client: httpx.AsyncClient, model: str) -> None:
        self._client = client
        self._model = model

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        request: dict[str, Any] = {
            "model": self._model,
            "stream": False,
            "think": False,
            "format": REPLY_SCHEMA,
            "options": OPTIONS,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message(question, passages)},
            ],
        }
        reply = await self._call("POST", "/api/chat", _Reply, request)
        if reply.done_reason == "length":
            raise ModelError(
                f"{self._model} ran out of room before finishing its answer", "answer_cut_off"
            )
        try:
            draft = Draft.model_validate_json(reply.message.content)
        except ValidationError as exc:
            raise ModelError(
                f"{self._model} didn't reply in the requested format", "bad_reply"
            ) from exc
        usage = ModelUsage(
            load_ms=_ms(reply.load_duration),
            prompt_ms=_ms(reply.prompt_eval_duration),
            prompt_tokens=reply.prompt_eval_count,
            answer_ms=_ms(reply.eval_duration),
            answer_tokens=reply.eval_count,
        )
        return ModelReply(draft=draft, usage=usage)

    async def digest(self) -> str:
        """Identifies the exact weights: a tag can point to new ones after a pull."""
        tags = await self._call("GET", "/api/tags", _Tags)
        for tag in tags.models:
            # Ollama fills in ":latest" when a name has no tag.
            if tag.name in (self._model, f"{self._model}:latest"):
                return tag.digest
        raise self._missing()

    def _missing(self) -> ModelError:
        return ModelError(
            f"Ollama doesn't have {self._model}; run: ollama pull {self._model}",
            "model_missing",
            ErrorClass.INVALID,
        )

    async def _call[T: BaseModel](
        self, method: str, path: str, shape: type[T], body: dict[str, Any] | None = None
    ) -> T:
        try:
            response = await self._client.request(method, path, json=body)
            response.raise_for_status()
            return shape.model_validate_json(response.content)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise self._missing() from exc
            raise ModelError(
                f"Ollama returned HTTP {exc.response.status_code}", "server_error"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ModelError(
                "Ollama took too long to reply", "timeout", ErrorClass.PROVIDER_TIMEOUT
            ) from exc
        except httpx.HTTPError as exc:
            # Only the host and port: an address can hold a password.
            host = self._client.base_url.netloc.decode()
            raise ModelError(
                f"Can't reach Ollama at {host}", "unreachable", ErrorClass.TRANSIENT
            ) from exc
        except ValidationError as exc:
            raise ModelError("Ollama's reply had an unexpected shape", "bad_reply") from exc
