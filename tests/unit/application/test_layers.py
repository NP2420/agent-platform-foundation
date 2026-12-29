import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

import agent_platform.application

FILES = sorted(Path(agent_platform.application.__file__).parent.glob("*.py"))


def parts_used(source: str) -> set[str]:
    """The parts of agent_platform that a module in `application` imports."""
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            origin = resolve_name(module, "agent_platform.application")
            names += [f"{origin}.{alias.name}" for alias in node.names]
    return {name.split(".")[1] for name in names if name.startswith("agent_platform.")}


def test_use_cases_never_import_a_kind_of_search_model_or_store() -> None:
    """They are handed in, so any of them can be swapped."""
    used = set[str]().union(*(parts_used(file.read_text(encoding="utf-8")) for file in FILES))

    assert used == {"application", "domain"}


@pytest.mark.parametrize(
    "source",
    [
        "from agent_platform.retrieval.ranking import KeywordSearch",
        "from agent_platform import retrieval",
        "from ..retrieval import ranking",
        "import agent_platform.retrieval.ranking as r",
        "def f():\n    from agent_platform.retrieval import ranking",
    ],
)
def test_every_way_of_importing_is_noticed(source: str) -> None:
    assert parts_used(source) == {"retrieval"}
