import json
from pathlib import Path
from typing import Any

import pytest
import typer
from pydantic import BaseModel
from typer.testing import CliRunner, Result

from agent_platform.application.ports import ModelError
from agent_platform.domain.events import ModelDetails, Setting
from agent_platform.domain.passages import Passage
from agent_platform.evals import judge_run as command
from agent_platform.evals.judge import Verdict
from agent_platform.evals.judge_run import Judged, Judgement
from agent_platform.models.ollama import OllamaModel

# What the answering run holds: an answer, whether its words matched, and the judge's reply to it.
ANSWERS = {
    "good": ("It is 350 bar.", True),
    "opposite": ("It is not 350 bar.", True),
    "reworded": ("Three hundred and fifty bar.", False),
}
GOOD = Verdict(why="The page gives 350 bar.", right=True)
BAD = Verdict(why="The page gives\n350 bar.\x1b[2J", right=False)


def saved(folder: Path) -> Path:
    def result(name: str, text: str, matched: bool) -> dict[str, object]:
        score = {"behaved": True, "found": True, "cited": True, "correct": matched}
        case = {
            "id": name,
            "category": "single-source",
            "question": "What is the limit?",
            "should_answer": True,
            "facts": [["350 bar"]],
            "sources": [["pump.md > Limits"]],
        }
        reply: dict[str, object] = {"status": "answered", "text": text, "quotes": []}
        reply |= {"sections": [], "score": score, "outcome": "passed"}
        return {"case": case, "seconds": 1.0, "reply": reply}

    results = [result(name, *answer) for name, answer in ANSWERS.items()]
    run = {"started": "2026-12-30T10:00:00Z", "model": "small", "model_digest": "abc"}
    run |= {"options": {}, "prompt_version": "p1", "code": "c1", "corpus": "docs v1"}
    path = folder / "run.json"
    path.write_text(json.dumps(run | {"cases_digest": "e1", "results": results}), encoding="utf-8")
    return path


def judging(
    monkeypatch: pytest.MonkeyPatch,
    replies: dict[str, Verdict | ModelError],
    version: str = "docs v1",
) -> list[str]:
    """Replaces the model and the documents, and returns what the model is shown."""
    shown: list[str] = []

    async def fill_in(
        self: OllamaModel, system: str, user: str, schema: dict[str, Any], shape: type[BaseModel]
    ) -> object:
        shown.append(user)
        [reply] = [replies[name] for name, (text, _) in ANSWERS.items() if user.endswith(text)]
        if isinstance(reply, ModelError):
            raise reply
        return reply

    async def details(self: OllamaModel) -> ModelDetails:
        seed = Setting(name="seed", value=42)
        return ModelDetails(digest="def", server_version="0.40.18", settings=(seed,))

    def documents(dataset: Path) -> tuple[list[Passage], str]:
        page = Passage(file="pump.md", heading="Limits", status="Draft", text="350 bar")
        return [page, page.model_copy(update={"text": "Second piece."})], version

    monkeypatch.setattr(OllamaModel, "fill_in", fill_in)
    monkeypatch.setattr(OllamaModel, "details", details)
    monkeypatch.setattr(command, "documents", documents)
    return shown


def judge(folder: Path) -> Result:
    app = typer.Typer()
    app.command()(command.main)
    arguments = [str(saved(folder)), "--model", "big:8b", "--dataset", str(folder)]
    return CliRunner().invoke(app, arguments)


def judgement(folder: Path) -> Judgement:
    [path] = (folder / "judged").glob("*.json")
    return Judgement.model_validate_json(path.read_bytes())


def test_every_answer_gets_a_verdict_that_is_saved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    judging(monkeypatch, {"good": GOOD, "opposite": BAD, "reworded": GOOD})

    done = judge(tmp_path)

    assert done.exit_code == 0
    assert "2/3 opposite: NOT RIGHT\n" in done.stdout
    assert "Right: 2\nNot right: 1\nNo verdict: 0\n" in done.stdout
    result = judgement(tmp_path)
    assert (result.run, result.model, result.model_digest) == ("run", "big:8b", "def")
    assert [each.verdict for each in result.judged] == [GOOD, BAD, GOOD]


def test_a_reply_it_cannot_use_is_no_verdict(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    broken = ModelError("big:8b didn't reply in the requested format")
    judging(monkeypatch, {"good": broken, "opposite": broken, "reworded": GOOD})

    shown = judge(tmp_path).stdout

    assert "Right: 1\nNot right: 0\nNo verdict: 2\n" in shown
    assert "1/3 good: no verdict: big:8b didn't reply in the requested format" in shown
    assert judgement(tmp_path).judged[0].verdict == str(broken)


def test_the_judge_sees_the_whole_page_but_no_score(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    shown = judging(monkeypatch, dict.fromkeys(ANSWERS, GOOD))

    judge(tmp_path)

    assert len(shown) == len(ANSWERS)
    for text in shown:
        assert "[pump.md > Limits]\nDocument status: Draft\n350 bar\nSecond piece." in text
        assert not any(word in text for word in ("passed", "misled", "correct"))


def test_documents_that_have_changed_since_the_run_are_pointed_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    judging(monkeypatch, dict.fromkeys(ANSWERS, GOOD), version="docs v2")

    assert "the run used docs v1, and these documents are docs v2" in judge(tmp_path).stdout
    assert judgement(tmp_path).corpus == "docs v2"


def test_verdicts_are_kept_when_ollama_stops_halfway(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    gone = ModelError("Can't reach Ollama at ollama", "unreachable")
    shown = judging(monkeypatch, {"good": GOOD, "opposite": gone, "reworded": GOOD})

    done = judge(tmp_path)

    assert done.exit_code == 1
    assert "Can't reach Ollama" in done.stderr
    assert "The verdicts so far are in" in done.stderr
    assert len(shown) == 2
    assert judgement(tmp_path).judged == (Judged(case="good", verdict=GOOD),)


def test_a_folder_that_cannot_be_used_is_found_before_judging(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    shown = judging(monkeypatch, dict.fromkeys(ANSWERS, GOOD))
    (tmp_path / "judged").write_text("a file", encoding="utf-8")

    assert judge(tmp_path).exit_code == 1
    assert not shown
