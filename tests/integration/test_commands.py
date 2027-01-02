import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from agent_platform.application.ports import RunContent
from agent_platform.cli import RUNS
from agent_platform.domain.events import Event, replay
from agent_platform.domain.runs import Cancelled, Completed, RequestedBy
from agent_platform.evals.report import Run
from agent_platform.evals.scoring import Outcome
from agent_platform.models.ollama import OPTIONS
from agent_platform.models.prompt import PROMPT_VERSION, REPLY_SCHEMA, SYSTEM_PROMPT

REPLY = {
    "quotes": [{"passage": 1, "text": "pressure is 350 bar"}],
    "answered": True,
    "text": "It is 350 bar.",
}


# Not 127.0.0.1: with mirrored networking, WSL sends that address through Windows, and a server
# inside WSL can't be reached there (https://github.com/microsoft/WSL/issues/10855).
HOST = "127.0.0.2"


class FakeOllama(HTTPServer):
    """Answers like Ollama's HTTP API, always with REPLY, and keeps every chat request."""

    def __init__(self) -> None:
        super().__init__((HOST, 0), _Handler)
        self.chats: list[dict[str, Any]] = []
        # Cleared by a test that wants a question to go unanswered.
        self.may_answer = threading.Event()
        self.may_answer.set()
        self.url = f"http://{HOST}:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        tags = {"models": [{"name": "small:4b", "digest": "a" * 64}]}
        self._reply({"version": "0.40.18"} if self.path == "/api/version" else tags)

    def do_POST(self) -> None:
        assert isinstance(self.server, FakeOllama)
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/api/show":
            self._reply({"details": {}})
            return
        self.server.chats.append(json.loads(body))
        if not self.server.may_answer.is_set():
            self.server.may_answer.wait(60)
            return
        self._reply(
            {
                "message": {"content": json.dumps(REPLY)},
                "done_reason": "stop",
                "eval_count": 120,
                "eval_duration": 12_000_000_000,
            }
        )

    def _reply(self, body: object) -> None:
        content = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def ollama() -> Iterator[FakeOllama]:
    with FakeOllama() as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        yield server
        server.shutdown()
        thread.join()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    source = "# Limits\nPump pressure is 350 bar.\n"
    (tmp_path / "docs" / "pump.md").write_text(source, encoding="utf-8")
    return tmp_path


def environment(**settings: str) -> dict[str, str]:
    # A proxy that isn't there: a request that used it would fail.
    proxies = dict.fromkeys(("HTTP_PROXY", "http_proxy", "ALL_PROXY"), f"http://{HOST}:9")
    return os.environ | proxies | {"NO_PROXY": "", "no_proxy": ""} | settings


def run(*command: str, cwd: Path, **settings: str) -> str:
    env = environment(**settings)
    done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=60)  # noqa: S603
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_ask_goes_from_a_folder_straight_to_the_model_and_back(
    ollama: FakeOllama, repo: Path
) -> None:
    program = "from agent_platform.cli import app; app()"
    shown = run(
        *(sys.executable, "-c", program, "ask", "What is the pump pressure?"),
        cwd=repo,
        AGENT_MODEL="small:4b",
        OLLAMA_BASE_URL=ollama.url,
    )

    assert shown == (
        '  It is 350 bar.\n\nQUOTES\n  [1] pump.md > Limits\n      "pressure is 350 bar"\n'
    )
    [chat] = ollama.chats
    system, user = chat.pop("messages")
    assert system == {"role": "system", "content": SYSTEM_PROMPT}
    assert user["content"].endswith("Question: What is the pump pressure?")
    # Saved runs are only comparable while these stay the same.
    assert chat == {
        "model": "small:4b",
        "stream": False,
        "think": False,
        "shift": False,
        "format": REPLY_SCHEMA,
        "options": {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 1000},
    }

    [events_file] = (repo / RUNS).glob("*.events.jsonl")
    [content_file] = (repo / RUNS).glob("*.content.json")
    lines = events_file.read_bytes().splitlines()
    events = [TypeAdapter[Event](Event).validate_json(line) for line in lines]
    assert isinstance(replay(events), Completed)
    content = RunContent.model_validate_json(content_file.read_bytes())
    assert content.run_id == events[0].run_id
    assert content.question == "What is the pump pressure?"
    assert content.answer is not None
    assert content.answer.text == "It is 350 bar."

    again = run(sys.executable, "-c", program, "show", cwd=repo)
    assert shown in again
    assert "  writing the answer  12.0 s   120 tokens\n" in again


def test_an_eval_run_goes_from_a_commit_to_a_scored_report(ollama: FakeOllama, repo: Path) -> None:
    who = ("-c", "user.name=T", "-c", "user.email=t@example.com")
    run("git", "init", "-q", cwd=repo)
    run("git", "add", ".", cwd=repo)
    run("git", *who, "commit", "-qm", "docs", cwd=repo)
    commit = run("git", "rev-parse", "HEAD", cwd=repo).strip()
    # The run must use the documents at that commit, not the newer ones around it.
    pump = repo / "docs" / "pump.md"
    pump.write_text("# Limits\nPump pressure is 900 bar.\n", encoding="utf-8")
    run("git", *who, "commit", "-qam", "change", cwd=repo)
    pump.write_text("# Limits\nUnknown.\n", encoding="utf-8")
    case: dict[str, object] = {
        "category": "single-source",
        "question": "What is the pump pressure?",
        "should_answer": True,
        "sources": [["pump.md > Limits"]],
    }
    cases = [case | {"id": "right", "facts": [["350 bar"]]}]
    cases += [case | {"id": "wrong", "facts": [["900 bar"]]}]
    dataset = repo / "questions"
    dataset.mkdir()
    lines = "".join(json.dumps(case) + "\n" for case in cases)
    (dataset / "cases.jsonl").write_text(lines, encoding="utf-8")
    corpus = json.dumps({"commit": commit, "folder": "docs"})
    (dataset / "corpus.json").write_text(corpus, encoding="utf-8")

    shown = run(
        *(sys.executable, "-m", "agent_platform.evals", "--model", "small:4b"),
        *("--dataset", str(dataset), "--out", "new/out"),
        cwd=repo,
        OLLAMA_BASE_URL=ollama.url,
    )

    assert "1/2 pass" in shown
    assert "2/2 FAIL" in shown
    assert "small:4b: passed 1/2" in shown
    [saved] = (repo / "new" / "out").glob("*.json")
    result = Run.model_validate_json(saved.read_bytes())
    # The questions are in another repository here, as the private ones will be.
    project = Path(__file__).parents[2]
    assert run("git", "rev-parse", "HEAD", cwd=project).startswith(result.code.split("-")[0])
    assert (result.options, result.prompt_version) == (OPTIONS, PROMPT_VERSION)
    assert all(r.seconds > 0 for r in result.results)
    assert (result.model_digest, result.server_version) == ("a" * 64, "0.40.18")
    assert result.cases_digest == hashlib.sha256(lines.encode()).hexdigest()[:12]
    assert result.corpus == f"docs at {commit[:12]}"
    outcomes = [r.reply if isinstance(r.reply, str) else r.reply.outcome for r in result.results]
    assert outcomes == [Outcome.PASSED, Outcome.MISLED]
    [report] = (repo / "new" / "out").glob("*.md")
    assert "Wrong with no warning: 1, " in report.read_text(encoding="utf-8")
    assert not (repo / RUNS).exists()


def test_ctrl_c_is_saved_as_a_cancelled_run(ollama: FakeOllama, repo: Path) -> None:
    def saved() -> list[bytes]:
        return [line for f in (repo / RUNS).glob("*.jsonl") for line in f.read_bytes().splitlines()]

    # A shell that runs the tests in the background makes its children ignore Ctrl+C.
    listen = "import signal; signal.signal(signal.SIGINT, signal.default_int_handler); "
    program = listen + "from agent_platform.cli import app; app()"
    command = [sys.executable, "-c", program, "ask", "What is the pump pressure?"]
    env = environment(OLLAMA_BASE_URL=ollama.url, AGENT_MODEL="small:4b")
    ollama.may_answer.clear()
    with subprocess.Popen(command, cwd=repo, env=env, stderr=subprocess.PIPE) as asked:  # noqa: S603
        give_up = time.monotonic() + 30
        while len(saved()) < 3 and time.monotonic() < give_up:
            time.sleep(0.05)
        asked.send_signal(signal.SIGINT)
        _, errors = asked.communicate(timeout=30)
    ollama.may_answer.set()

    assert asked.returncode == 130
    assert b"Traceback" not in errors
    events = [TypeAdapter[Event](Event).validate_json(line) for line in saved()]
    assert replay(events) == Cancelled(requested_by=RequestedBy.USER)
