# First End-to-End Run: Cited Answers From a Local Model

**Observed:** 2026-12-21 · **Status:** Exploratory. 20 questions, one laptop, graded by the assistant; the owner's own check is still to come.

A throwaway script ([`spike_ask.py`](https://github.com/NP2420/agent-platform-foundation/blob/f08f3375ba78df335a6324540f59984dbf053356/scripts/spike_ask.py), since deleted) answered questions about this repository's docs: keyword search (BM25), the top six passages, one model call, a cited answer. It was built to see how the simplest version fails before designing around guesses.

## Runs

16 questions the docs answer (one with a false premise) and 4 they don't. Temperature 0, seed 42, 8K context, thinking off, Ollama on the RTX 4050 laptop.

| Run | Model | Search | Evidence | Right | Partly | Wrong | Declined correctly | Median time |
|---|---|---|---|---:|---:|---:|---:|---:|
| 1 | `nemotron-3-nano:4b` | Plain words | Passage numbers | 11/16 | 2 | 3 | 4/4 | 1.4 s |
| 2 | `nemotron-3-nano:4b` | Stop words, simple stemming | Passage numbers | 11/16 | 2 | 3 | 4/4 | 1.3 s |
| 3 | `nemotron-3-nano:4b` | As run 2 | Checked quotes | 11/16 | 2 | 3 | 3/4 | 2.8 s |
| 4 | `qwen3:4b-q4_K_M` | As run 2 | Checked quotes | 13/16 | 2 | 1 | 4/4 | 5.4 s |

The totals are too small to rank anything. The individual failures are the finding.

## What failed

- **Right answers with wrong citations.** In run 1, 4 of 12 cited answers pointed to a passage that didn't support them. Checking that the cited passage exists caught none of them.
- **Superseded text.** Asked for the authoritative type checker, runs 2 and 3 answered mypy, from [ADR 0014](../adr/0014-python-toolchain.md), which [ADR 0015](../adr/0015-pyright.md) replaced. Run 3 quoted both documents and still chose the old one. The passage doesn't say it is superseded; only the document's status line does.
- **An invented answer.** Run 3 said the platform is deployed "in the Japan region". The quote check flagged it.
- **A real quote that proves nothing.** Run 3 gave the right spend limit with a true quote about something else. A quote check shows that text exists, not that it supports the claim.
- **Declining although the answer was there.** Run 3 did this on two questions. Search wasn't the cause.
- **Declining in its own words.** Run 4 declined twice without the exact phrase, so matching on that phrase would have scored them as answers.
- **False alarms.** Quotes shortened with "..." fail an exact match.

## What it changes

- An answer carries quotes, and code checks them. Whether a quote supports its claim is graded separately.
- Abstaining is its own field in the answer, never a phrase to match.
- A passage carries its document's status, and superseded text is marked or ranked lower.
- `qwen3:4b-q4_K_M` is the starting default, to be confirmed by the eval set.

## Limits

The questions were written by someone who knew the docs, and the search change was tuned on the same questions. Run 4 changed only the model from run 3, but Qwen wasn't run without quotes. The reports are local and not committed.
