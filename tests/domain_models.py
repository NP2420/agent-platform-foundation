"""Discover domain models for structural tests."""

import importlib
import pkgutil

import agent_platform.domain
from agent_platform.domain.base import DomainModel


def domain_models() -> list[type[DomainModel]]:
    for module_info in pkgutil.walk_packages(
        agent_platform.domain.__path__,
        "agent_platform.domain.",
    ):
        importlib.import_module(module_info.name)

    stack: list[type[DomainModel]] = [DomainModel]
    visited: set[type[DomainModel]] = set()
    models: list[type[DomainModel]] = []

    while stack:
        cls = stack.pop()

        if cls not in visited:
            visited.add(cls)
            stack.extend(cls.__subclasses__())

            # Test classes subclass DomainModel too; only package models count.
            module = cls.__module__

            if module == "agent_platform.domain" or module.startswith("agent_platform.domain."):
                models.append(cls)

    return models
