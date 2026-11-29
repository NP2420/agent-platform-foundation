# ADR 0022: Dependency Licences, Code Scanning, and Coverage

- **Status:** Accepted; amended 2026-11-28 (see the end)
- **Date:** 2026-11-27
- **Extends:** [ADR 0020](0020-data-and-model-governance.md) (licences, now for code dependencies too) and [ADR 0021](0021-supply-chain-and-releases.md) (required checks)

## Context

ADR 0020 governs the licences of the corpus and the models, but not of the Python packages the product ships with. Nothing scans our own source for security bugs; zizmor covers workflows only. Nothing measures which code the tests reach.

Checking this turned up two licences in the planned stack that a permissive-only policy would block: psycopg 3 (our chosen database driver, [ADR 0019](0019-search-architecture.md)) is LGPL-3.0, and certifi (pulled in through httpx by the Anthropic and Ollama clients) is MPL-2.0.

## Decision

**Licences.** A `licenses` CI job checks **runtime dependencies only**. Dev tools aren't shipped, so their licences don't bind the product. It installs the locked runtime dependencies plus the `licenses` dependency group (pip-licenses), and fails on any licence string not in `licenses-allowed.txt`.

- **Allowed:** permissive licences (MIT, BSD, Apache-2.0, ISC, PSF-2.0, 0BSD, Unlicense, CC0-1.0, Zlib) and weak copyleft (MPL-2.0, LGPL-2.1, LGPL-3.0). Weak-copyleft packages may be imported unmodified; any change to their files stays under their licence.
- **Never allowed:** GPL, AGPL, SSPL, and unknown licences.
- **Exact strings.** Packages report licences inconsistently ("MIT", "MIT License", SPDX expressions), so the file lists exact strings. A new string fails until someone reviews it, and the PR that adds it names the package.

Verified locally: the check passes on today's tree; a simulated future stack (psycopg, httpx, Pydantic) passes; adding pylint (GPL-2.0-or-later) fails.

**Code scanning.** CodeQL default setup, enabled in repository settings with the default query suite. It scans PRs and runs weekly, and supports Python 3.15 syntax since CodeQL 2.27.3. The `protect-master` ruleset blocks merges on high-severity or worse code-scanning alerts.

**Coverage.** coverage.py with branch coverage runs the test suite in CI and writes a Markdown report to the job summary. There is no minimum: with one test today, any number would be arbitrary. Revisit with diff coverage (changed lines only) once real code exists.

**Required checks** on `master` become: `lint, types, tests`, `audit`, `licenses`, `pr title`, `zizmor`, plus the code-scanning rule.

## Consequences

- A dependency with a new licence string blocks its PR until the string is reviewed. That's intended.
- CodeQL adds a few minutes per PR, running in parallel with CI.
- Coverage is visible on every run, without a gate.

## Revisit when

A copyleft dependency needs modifying, the product ships as a distributed binary rather than a service, or the test suite is large enough for a coverage gate to mean something.

## Amendment, 2026-11-28

Agreed with the owner in the M1.2 design review. Where this section and the text above disagree, this section wins.

**The `domain` package requires 100% branch coverage,** enforced in CI. The rest of the repository stays report-only, as above.

**Why the exception.** The domain is small, pure, and deterministic: no I/O, clock, or randomness. Full branch coverage of it is realistic, and a branch no test reaches there is usually a rule no test checks, such as an illegal transition.

**What it doesn't prove.** Coverage shows which branches ran, not whether a test would notice a wrong result. So when the state machine lands, a one-off mutation-testing run checks that the tests fail when small bugs are introduced, and its results go in a learning note. Mutation testing is not a merge gate.

**Revisit when** the domain grows large enough that the gate encourages tests that only reach lines without checking behaviour.

**When copyleft obligations apply** (replaces "ships as a distributed binary rather than a service" under Revisit when). LGPL-3.0 builds on GPLv3's definitions: to convey is any propagation that lets others make or receive copies, and mere interaction over a network without a copy is not conveying ([GPLv3, section 0](https://www.gnu.org/licenses/gpl-3.0.en.html)). Running the platform as a service, or publishing this repository (which declares dependencies but contains none of their code), conveys nothing. Before conveying the application or any combined work that contains dependency code (container images, installers, on-prem packages, or wheels and source packages that bundle dependencies), review the LGPL and MPL obligations: licence texts and notices, source availability, the user's ability to replace an LGPL library, and the notices of native libraries bundled inside binary wheels, which the licence scan can't see (psycopg's binary package bundles libpq, for example). That review includes legal review. Publishing a container image is the likeliest first trigger.

**The licence scan's scope, made exact.** pip-licenses skips its own dependencies by default, matched by name. Reproduced 2026-11-28: with `prettytable` (which pip-licenses also depends on) added as a runtime dependency, the current job never checked it. From C1 the job uses two locked environments: the runtime environment alone (`uv sync --locked --no-dev --exact`), and pip-licenses in a separate one (`UV_PROJECT_ENVIRONMENT=.tools/licenses uv sync --locked --only-group licenses`), which scans the runtime environment with `--python .venv/bin/python --with-system`. Verified: the scan then lists exactly the installed runtime packages. Both environments stay locked, so the cooldown and the audit cover the tool too.

**Code scanning, precisely.** CodeQL default setup scans pushes, PRs, and a weekly schedule. GitHub disables the weekly scan after six months without a push or PR, and it starts only once a push or PR has triggered an analysis, so during a quiet stretch new CodeQL queries don't run against our code; any push restarts it. The `protect-master` rule "Require code scanning results" requires the **CodeQL** tool, with **Security alerts: High or higher** and **Alerts: Errors**. It blocks a merge while the required analysis is still running, and it only considers alerts on lines the PR changes: alerts already on `master` don't block, so they are triaged from the Security tab.
