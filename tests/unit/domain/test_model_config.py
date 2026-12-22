from domain_models import domain_models
from pydantic import ConfigDict

from agent_platform.domain.base import DomainModel

REQUIRED_CONFIG: dict[str, object] = {
    "strict": True,
    "frozen": True,
    "extra": "forbid",
    "revalidate_instances": "always",
    "validate_default": True,
    "allow_inf_nan": False,
}


def config_violations(cls: type[DomainModel]) -> dict[str, object]:
    config: dict[str, object] = dict(cls.model_config)
    violations: dict[str, object] = {}

    for key, expected in REQUIRED_CONFIG.items():
        if config.get(key) != expected:
            violations[key] = config.get(key)

    return violations


def test_all_domain_models_have_required_config() -> None:
    models = domain_models()

    assert DomainModel in models
    failures = {cls.__qualname__: config_violations(cls) for cls in models}
    assert {name: wrong for name, wrong in failures.items() if wrong} == {}


def test_config_violations_detects_overrides() -> None:
    class BrokenModel(DomainModel):
        model_config = ConfigDict(frozen=False)

    assert config_violations(BrokenModel) == {"frozen": False}


def test_domain_models_excludes_test_classes() -> None:
    class LocalModel(DomainModel):
        pass

    assert LocalModel not in domain_models()
