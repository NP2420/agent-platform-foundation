from hypothesis import settings


def test_ci_profile_is_deterministic() -> None:
    ci = settings.get_profile("ci")
    assert ci.derandomize
    assert ci.database is None
    assert ci.deadline is None


def test_explore_profile_is_random_and_reproducible() -> None:
    explore = settings.get_profile("explore")
    assert not explore.derandomize
    assert explore.print_blob
    assert explore.max_examples > settings.get_profile("ci").max_examples


def test_dev_profile_keeps_the_example_database() -> None:
    dev = settings.get_profile("dev")
    assert not dev.derandomize
    assert dev.database is not None
