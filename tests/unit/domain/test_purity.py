import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

import agent_platform.domain

DOMAIN_DIR = Path(agent_platform.domain.__file__).parent
SRC_DIR = DOMAIN_DIR.parent.parent

# Imports are allowed only from the domain or approved top-level modules.
ALLOWED_TOP_LEVEL = frozenset(
    {"collections", "datetime", "enum", "math", "re", "typing", "unicodedata", "uuid", "pydantic"}
)

# Check banned names wherever they appear, regardless of aliases or access path.
BANNED_NAMES = frozenset(
    {"now", "utcnow", "today"}  # reading the clock
    | {f"uuid{n}" for n in range(1, 9)}  # generating IDs
    | {"getnode"}  # reading the machine's MAC address
    | {"model_construct", "model_copy"}  # skipping validation (ADR 0016)
    | {"SkipValidation", "PlainValidator", "WrapValidator"}  # replacing a field's validation
    # Data types the structural tests can't discover, because they aren't DomainModels.
    | {"BaseModel", "RootModel", "create_model", "dataclass", "NamedTuple", "TypedDict"}
    | {"FilePath", "DirectoryPath", "NewPath", "SocketPath"}  # Pydantic types that check the disk
    | {"ImportString"}  # a Pydantic type that imports code while validating
)
BANNED_BUILTINS = frozenset(
    {"open", "print", "input", "breakpoint", "eval", "exec", "compile", "__import__"}
)


def is_allowed(module: str) -> bool:
    if module == "agent_platform.domain" or module.startswith("agent_platform.domain."):
        return True
    return module.split(".")[0] in ALLOWED_TOP_LEVEL


def violations(source: str, package: str) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        match node:
            case ast.Import(names=aliases):
                found += [
                    f"line {node.lineno}: import {a.name}"
                    for a in aliases
                    if not is_allowed(a.name)
                ]
            case ast.ImportFrom(module=module, names=aliases, level=level):
                try:
                    target = resolve_name("." * level + (module or ""), package)
                except ImportError:
                    found.append(f"line {node.lineno}: relative import outside the package")
                    continue
                if not is_allowed(target):
                    found.append(f"line {node.lineno}: import from {target}")
                found += [
                    f"line {node.lineno}: import {a.name}"
                    for a in aliases
                    if a.name in BANNED_NAMES or a.name == "*"
                ]
            case ast.Attribute(attr=attr) if attr in BANNED_NAMES:
                found.append(f"line {node.lineno}: .{attr}")
            # Only reads: a field or variable may be named "input"; calling the builtin may not.
            case ast.Name(id=name, ctx=ast.Load()) if name in BANNED_BUILTINS:
                found.append(f"line {node.lineno}: {name}")
            # With no argument, astimezone() converts to the machine's time zone.
            case ast.Call(func=ast.Attribute(attr="astimezone"), args=[], keywords=[]):
                found.append(f"line {node.lineno}: .astimezone() without a time zone")
            case _:
                pass
    return found


def test_domain_code_is_pure() -> None:
    files = sorted(DOMAIN_DIR.rglob("*.py"))
    assert DOMAIN_DIR / "ids.py" in files
    found = {
        str(path.relative_to(SRC_DIR)): problems
        for path in files
        if (
            problems := violations(
                path.read_text(encoding="utf-8"),
                ".".join(path.relative_to(SRC_DIR).parts[:-1]),
            )
        )
    }
    # DomainModel itself is the one class allowed to build on BaseModel.
    assert found == {"agent_platform/domain/base.py": ["line 3: import BaseModel"]}


IMPURE = {
    "io module": "import os.path as p",
    "logging": "from logging import getLogger",
    "clock module": "import time",
    "randomness": "import random",
    "future import": "from __future__ import annotations",
    "outer layer": "from agent_platform.application.ports import Clock",
    "relative escape": "from ..adapters import system",
    "relative beyond top level": "from .... import x",
    "import in a function": "def f():\n    import time",
    "type-checking import": (
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from agent_platform.application.ports import Clock"
    ),
    "star import": "from uuid import *",
    "aliased now": "from datetime import datetime as dt\nx = dt.now()",
    "aliased today": "import datetime as d\nx = d.date.today()",
    "now on an instance": "def f(t):\n    return t.utcnow()",
    "astimezone without a zone": "y = x.astimezone()",
    "aliased uuid import": "from uuid import uuid7 as make",
    "aliased uuid module": "import uuid as u\nx = u.uuid4()",
    "model_construct": "x = M.model_construct()",
    "model_copy": "x = m.model_copy(update={})",
    "model_copy saved": "copy = m.model_copy",
    "aliased FilePath": "from pydantic import FilePath as Existing",
    "FilePath attribute": "import pydantic as p\nx: p.FilePath",
    "aliased ImportString": "from pydantic import ImportString as Code",
    "ImportString attribute": "import pydantic\nx: pydantic.ImportString",
    "SkipValidation": "from pydantic import SkipValidation",
    "PlainValidator attribute": "import pydantic as p\nx = p.PlainValidator(str)",
    "WrapValidator": "from pydantic import WrapValidator",
    "plain BaseModel": "from pydantic import BaseModel",
    "RootModel": "from pydantic import RootModel",
    "create_model": "from pydantic import create_model",
    "Pydantic dataclass": "from pydantic.dataclasses import dataclass",
    "NamedTuple": "from typing import NamedTuple",
    "TypedDict": "from typing import TypedDict",
    "open": "with open('f') as f:\n    pass",
    "print": "print('x')",
    "print saved": "write = print",
    "input builtin": "x = input()",
    "dynamic import": "__import__('os')",
}

PURE = {
    "datetime types": "from datetime import UTC, datetime",
    "uuid type": "from uuid import UUID",
    "sibling module": "from .ids import RunId",
    "own package": "from agent_platform.domain.base import DomainModel",
    "pydantic": "from pydantic.types import UuidVersion",
    "regex": "import re",
    "astimezone to UTC": "y = x.astimezone(UTC)",
    "astimezone by keyword": "y = x.astimezone(tz=UTC)",
    "field named input": "class Step(DomainModel):\n    input: str",
    "variable named input": "input = 1",
}


@pytest.mark.parametrize("source", IMPURE.values(), ids=IMPURE.keys())
def test_checker_catches_impure_code(source: str) -> None:
    assert violations(source, "agent_platform.domain") != []


@pytest.mark.parametrize("source", PURE.values(), ids=PURE.keys())
def test_checker_allows_pure_code(source: str) -> None:
    assert violations(source, "agent_platform.domain") == []
