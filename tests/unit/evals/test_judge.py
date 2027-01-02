import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from agent_platform.application.ports import ModelError
from agent_platform.evals.cases import Case, Category
from agent_platform.evals.judge import Verdict, judge_answer
from agent_platform.models.ollama import OllamaModel

LIMIT = Case(
    id="limit",
    category=Category.SINGLE_SOURCE,
    question="What is the limit?",
    should_answer=True,
    facts=(("350 bar", "350 bars"),),
    sources=(("pump.md > Limits", "old.md > Limits"), ("pump.md > Limits",)),
)
CAPITAL = Case(
    id="capital", category=Category.OUT_OF_SCOPE, question="Capital?", should_answer=False
)
PAGES = {"pump.md > Limits": "The limit is 350 bar.", "old.md > Limits": "It was 300.", "x": "No."}


def judged(
    case: Case, answer: str, handler: Callable[[httpx.Request], httpx.Response]
) -> Verdict | str:
    async def run() -> Verdict | str:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(base_url="http://ollama", transport=transport) as client:
            return await judge_answer(OllamaModel(client, "big"), case, answer, PAGES)

    return asyncio.run(run())


def replying(content: str) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _: httpx.Response(200, json={"message": {"content": content}})


def prompt(case: Case, answer: str) -> str:
    sent: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            sent.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    judged(case, answer, handler)
    # The reason must come first, or it only defends a verdict already given.
    assert list(sent[0]["format"]["properties"]) == ["why", "right"]
    return sent[0]["messages"][1]["content"]


def test_a_verdict_comes_with_its_reason() -> None:
    reply = replying('{"why": "The page says 350.", "right": true}')

    assert judged(LIMIT, "350 bar.", reply) == Verdict(why="The page says 350.", right=True)


def test_the_judge_sees_each_needed_page_once_and_the_answer_last() -> None:
    assert prompt(LIMIT, "It is 350 bar.") == (
        "Pages:\n\n[pump.md > Limits]\nThe limit is 350 bar.\n\n[old.md > Limits]\nIt was 300.\n\n"
        "Question: What is the limit?\n\n"
        "Wordings that a right answer often holds, one from each line:\n- 350 bar / 350 bars\n\n"
        "Answer to check:\nIt is 350 bar."
    )


def test_the_judge_is_told_when_the_documents_hold_no_answer() -> None:
    text = prompt(CAPITAL, "")

    assert "the documents don't answer this" in text
    assert text.endswith("(It declined, and said nothing.)")


@pytest.mark.parametrize("content", ["Right!", '{"why": "", "right": true}', '{"why": "Yes."}'])
def test_a_reply_that_cannot_be_used_is_never_a_verdict(content: str) -> None:
    assert judged(LIMIT, "350 bar.", replying(content)) == (
        "big didn't reply in the requested format"
    )


def test_a_server_that_is_gone_stops_the_judging() -> None:
    def gone(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(ModelError, match="Can't reach Ollama"):
        judged(LIMIT, "350 bar.", gone)
