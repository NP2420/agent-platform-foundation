# ADR 0013: Branches, Pull Requests, and CI

- **Status:** Accepted; who writes the code amended 2026-12-21, the working copies 2026-12-26, and who writes the code again 2026-12-29 (see the end)
- **Date:** 2026-11-26

## Context

Companies review every change through pull requests with automated checks. The owner wants to practise that workflow. The assistant writes most of the code and the owner reviews it. The repository will be public on GitHub.

## Decision

- Each chunk of work happens on a feature branch and becomes one pull request.
- The assistant may commit and push to feature branches. It never commits to, pushes to, or merges into `master`.
- The owner reviews and merges every PR.
- CI (GitHub Actions) runs lint, type checks, and tests on every PR. Evals join once they can run in CI.
- A PR description states the objective, design and alternatives, files changed, commands run with their actual output, and the next step.
- Commits use the owner's GitHub noreply address, not a personal email.
- Licence: Apache-2.0.
- **Two working copies.** The owner works in a clone on WSL ext4 (fast, and the only place Ollama is reachable). The assistant works in the Windows-side folder it can access, and runs unit tests on a scratch copy on its own disk. The owner's clone fetches the assistant's branches from that folder as a git remote named `assistant`, runs integration tests and evals, pushes to GitHub, and opens the PR. Measurements behind this are in the [environment baseline](../research/2026-11-25-environment-baseline.md).

## Consequences

- This replaces the earlier rule that assistants never commit. The new boundary is `master`.
- Branch protection on `master` (PR required, CI must pass) is configured once the remote exists.
- Personal data, private eval sets, secrets, and model weights must never reach any branch, because every branch is public.

## Revisit when

Collaborators join, or the review load makes a different flow necessary.

## Amendment, 2026-12-21

The owner writes the core logic and the assistant writes adapters, plumbing, and most tests; the [roadmap](../project/roadmap.md#build-order) names the split for each step. The owner delegated the order of work and how it is organised to the assistant, which states each such choice openly. Architecture, dependencies, security rules, and merging stay with the owner.

## Amendment, 2026-12-26

This replaces two points above. There is one working copy, in the owner's Windows folder, used from WSL; the second clone and the `assistant` remote fell out of use. The cost is a slower disk ([measured](../research/2026-11-25-environment-baseline.md)). And the assistant no longer commits or pushes: it tests each change in its own clone and hands over a patch with a script, which the owner runs.

## Amendment, 2026-12-29

This replaces the split of 2026-12-21. The assistant writes the code. The owner approves each design, reviews every change, and writes a few short pieces chosen because they teach the most.

The owner runs the tests that decide something. Before each one the assistant explains what it is, why it is done this way, and what each result would mean.
