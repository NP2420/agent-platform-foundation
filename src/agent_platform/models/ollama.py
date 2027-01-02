"""Gets a drafted answer from a model served by Ollama."""

from collections.abc import Sequence
from ipaddress import ip_address
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from agent_platform.application.ports import (
    ModelError,
    ModelReply,
    ModelUsage,
    NextSearch,
    UnusableReplyError,
)
from agent_platform.domain.answers import Draft
from agent_platform.domain.events import Count, ModelDetails, Setting
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass
from agent_platform.models.prompt import (
    REPLY_SCHEMA,
    SEARCH_PROMPT,
    SEARCH_SCHEMA,
    SYSTEM_PROMPT,
    search_message,
    user_message,
)

# Fixed sampling, to keep answers as alike as possible. Two runs can still differ (ADR 0024).
OPTIONS: dict[str, int] = {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 1000}
# A few words are enough, and a model that rambles is stopped sooner.
SEARCH_OPTIONS = OPTIONS | {"num_predict": 300}
DEFAULT_ADDRESS = "http://127.0.0.1:11434"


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


class _Search(BaseModel):
    search_again: bool
    query: str


class _Error(BaseModel):
    error: str


class _Tag(BaseModel):
    name: str
    digest: str = Field(min_length=1, max_length=200)


class _Tags(BaseModel):
    models: list[_Tag]


class _Shown(BaseModel):
    # Where the model really runs, if that isn't the server we asked.
    remote_host: str = ""


class _Version(BaseModel):
    version: str = Field(min_length=1, max_length=100)


def ollama_address(text: str) -> httpx.URL:
    """Raises ValueError if this can't be an address. The message doesn't repeat it: an address
    can hold a password.
    """
    wrong = ValueError(f"an Ollama address looks like {DEFAULT_ADDRESS}")
    try:
        # A line copied from a Windows file can end in an invisible character.
        address = httpx.URL(text.strip())
        works = (
            address.scheme in ("http", "https")
            and address.host != ""
            and (address.port is None or 0 < address.port <= 65_535)
            # Ollama's own paths are added at the end. An "@" out here is part of a password.
            and not (address.query or address.fragment or "@" in address.path)
        )
    except httpx.InvalidURL, UnicodeError:
        raise wrong from None
    if not works:
        raise wrong
    return address


def is_this_computer(address: httpx.URL) -> bool:
    host = address.host.removesuffix(".")
    try:
        number = ip_address(host)
    except ValueError:
        return host == "localhost"
    # Linux takes 0.0.0.0 as this computer too.
    return number.is_loopback or number.is_unspecified


def connect(address: httpx.URL) -> httpx.AsyncClient:
    # The first call also loads the model into memory. Proxy settings are ignored, so documents
    # only ever go to the address given.
    return httpx.AsyncClient(base_url=address, timeout=180, trust_env=False)


def _ms(nanoseconds: int | None) -> int | None:
    return None if nanoseconds is None else nanoseconds // 1_000_000


def _usage(reply: _Reply) -> ModelUsage:
    return ModelUsage(
        load_ms=_ms(reply.load_duration),
        prompt_ms=_ms(reply.prompt_eval_duration),
        prompt_tokens=reply.prompt_eval_count,
        answer_ms=_ms(reply.eval_duration),
        answer_tokens=reply.eval_count,
    )


class OllamaModel:
    def __init__(self, client: httpx.AsyncClient, model: str) -> None:
        self._client = client
        self._model = model
        self._runs_here = False

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        user = user_message(question, passages)
        reply = await self._chat(SYSTEM_PROMPT, user, REPLY_SCHEMA, OPTIONS)
        return ModelReply(draft=self._read(reply, Draft), usage=_usage(reply))

    async def fill_in[T: BaseModel](
        self, system: str, user: str, schema: dict[str, Any], shape: type[T]
    ) -> T:
        """Any other form, filled in. Raises ModelError if the reply can't be used."""
        return self._read(await self._chat(system, user, schema, OPTIONS), shape)

    def _read[T: BaseModel](self, reply: _Reply, shape: type[T]) -> T:
        if reply.done_reason == "length":
            raise ModelError(
                f"{self._model} ran out of room before finishing its answer", "answer_cut_off"
            )
        try:
            return shape.model_validate_json(reply.message.content)
        except ValidationError as exc:
            raise ModelError(
                f"{self._model} didn't reply in the requested format", "bad_reply"
            ) from exc

    async def next_search(
        self, question: str, searches: Sequence[str], passages: Sequence[Passage]
    ) -> NextSearch:
        user = search_message(question, searches, passages)
        reply = await self._chat(SEARCH_PROMPT, user, SEARCH_SCHEMA, SEARCH_OPTIONS)
        try:
            # A reply cut off partway isn't whole JSON, so it ends up here too.
            search = _Search.model_validate_json(reply.message.content)
            # One line, because it's shown to the model again in a list of searches.
            query = " ".join(search.query.split()) if search.search_again else None
            return NextSearch(query=query, usage=_usage(reply))
        except ValidationError as exc:
            raise UnusableReplyError(
                f"{self._model} didn't say what to search for", "bad_reply"
            ) from exc

    async def _chat(
        self, system: str, user: str, schema: dict[str, Any], options: dict[str, int]
    ) -> _Reply:
        await self._refuse_cloud_models()
        request: dict[str, Any] = {
            "model": self._model,
            "stream": False,
            "think": False,
            # Without this, Ollama cuts half of a prompt that doesn't fit, and answers anyway.
            "shift": False,
            "format": schema,
            "options": options,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        return await self._call("POST", "/api/chat", _Reply, request)

    async def _refuse_cloud_models(self) -> None:
        """Raises ModelError if Ollama would pass the text on to another company's computers.

        Called before any text is sent. A local name can stand for a cloud model, so the server is
        asked too, once.
        """
        if self._runs_here:
            return
        # How Ollama itself recognises one: "gemma4:cloud", or "gpt-oss:120b-cloud".
        _, colon, tag = self._model.lower().rpartition(":")
        tag = tag.strip()
        elsewhere = colon != "" and "/" not in tag and (tag == "cloud" or tag.endswith("-cloud"))
        if not elsewhere:
            shown = await self._call("POST", "/api/show", _Shown, {"model": self._model})
            elsewhere = shown.remote_host != ""
        if elsewhere:
            raise ModelError(
                f"{self._model} runs in Ollama's cloud, not on your own server, so nothing was "
                "sent; choose another model",
                "cloud_model",
                ErrorClass.INVALID,
            )
        self._runs_here = True

    async def details(self) -> ModelDetails:
        await self._refuse_cloud_models()
        digest = await self._digest()
        server = await self._call("GET", "/api/version", _Version)
        settings = tuple(Setting(name=name, value=value) for name, value in OPTIONS.items())
        return ModelDetails(digest=digest, server_version=server.version, settings=settings)

    async def _digest(self) -> str:
        """Identifies the exact model: a tag can point to a new one after a pull."""
        tags = await self._call("GET", "/api/tags", _Tags)
        for tag in tags.models:
            # Ollama fills in ":latest" when a name has no tag.
            if tag.name in (self._model, f"{self._model}:latest"):
                return tag.digest
        raise self._missing()

    def _not_found(self, response: httpx.Response) -> ModelError:
        # Ollama says which model is missing. Anything else came from a wrong address.
        try:
            error = _Error.model_validate_json(response.content).error
        except ValidationError:
            error = ""
        if error.startswith("model ") and "not found" in error:
            return self._missing()
        return ModelError(
            f"The server at {self._host()} doesn't answer like Ollama; check the address, "
            "and any path in it, such as /v1",
            "not_ollama",
            ErrorClass.INVALID,
        )

    def _host(self) -> str:
        # Only the host and port: an address can hold a password.
        return self._client.base_url.netloc.decode()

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
                raise self._not_found(exc.response) from exc
            if "longer than the context length" in exc.response.text:
                raise ModelError(
                    f"too much text for {self._model} to read at once",
                    "prompt_too_long",
                    ErrorClass.INVALID,
                ) from exc
            raise ModelError(
                f"The server at {self._host()} returned HTTP {exc.response.status_code}",
                "server_error",
            ) from exc
        except httpx.TimeoutException as exc:
            raise ModelError(
                "Ollama took too long to reply", "timeout", ErrorClass.PROVIDER_TIMEOUT
            ) from exc
        except httpx.HTTPError as exc:
            raise ModelError(
                f"Can't reach Ollama at {self._host()}", "unreachable", ErrorClass.TRANSIENT
            ) from exc
        except ValidationError as exc:
            raise ModelError("Ollama's reply had an unexpected shape", "bad_reply") from exc
