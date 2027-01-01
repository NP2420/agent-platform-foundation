"""Asks one question with the real model and files. The command and the web page both use it."""

import unicodedata
from collections.abc import Callable
from pathlib import Path

import httpx

from agent_platform.adapters.run_files import NoRunFiles, RunFiles
from agent_platform.adapters.system import SystemClock, Uuid7Factory
from agent_platform.application.ports import PassageSearch
from agent_platform.application.recording import RecordedModel, RunLog, record_run
from agent_platform.domain.answers import Answer
from agent_platform.models.ollama import OllamaModel, connect
from agent_platform.models.prompt import PROMPT_VERSION

# Search and the prompt are sized for a question, not a pasted document.
MAX_QUESTION = 2_000


def question_problem(question: str) -> str | None:
    """Why this can't be asked, in words a person can be shown."""
    if not question.strip():
        return "the question is empty"
    if len(question) > MAX_QUESTION:
        return f"keep the question to {MAX_QUESTION:,} characters"
    if any(unicodedata.category(c) == "Cs" for c in question):
        return "the question has characters that aren't readable text"
    return None


class Asking:
    """One question, and what became of saving it."""

    def __init__(self, runs: Path | None) -> None:
        self._files = NoRunFiles() if runs is None else RunFiles(runs)
        self._log = RunLog(self._files, SystemClock(), Uuid7Factory())
        self.run_id = self._log.run_id

    @property
    def not_saved(self) -> str | None:
        """Why the run wasn't fully saved, if it wasn't."""
        return self._files.problem

    async def ask(
        self, question: str, load: Callable[[], PassageSearch], address: httpx.URL, model: str
    ) -> Answer:
        """Raises RunError if there is no answer to show."""
        async with connect(address) as client:
            recorded = RecordedModel(OllamaModel(client, model), self._log, model, PROMPT_VERSION)
            return await record_run(question, load, recorded, self._log)
