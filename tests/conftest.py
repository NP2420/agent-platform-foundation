"""Hypothesis profiles (evaluation spec, "Hypothesis profiles")."""

import os

from hypothesis import settings

# A new profile inherits from the active one, and Hypothesis activates its own
# "ci" profile on GitHub Actions, so each profile starts from the defaults.
_base = settings.get_profile("default")

# The same examples on every run, so a failing PR check always relates to the change.
settings.register_profile("ci", _base, derandomize=True, deadline=None, database=None)

# The weekly job: random, long, and printing a blob that reproduces any failure.
settings.register_profile("explore", _base, max_examples=2_000, deadline=None, print_blob=True)

# Timings on a Windows drive under WSL are too noisy for deadlines.
settings.register_profile("dev", _base, deadline=None)

_default = "ci" if os.environ.get("GITHUB_ACTIONS") == "true" else "dev"
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", _default))
