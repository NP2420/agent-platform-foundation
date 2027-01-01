# ADR 0017: Eval-First Development and Eval Methodology

- **Status:** Accepted; amended 2026-11-27, 2026-11-29, 2026-12-21, 2026-12-26, 2026-12-29, and 2026-12-30 (see the end)
- **Date:** 2026-11-26

## Context

Milestone 1 originally built the whole system and measured it in its last phase. Many AI teams instead build the eval set and scoring first, so each component is measured as it lands and regressions show up immediately. The owner's goal is production practice, where untested quality claims don't ship.

## Decision

**Order.** The eval harness and first cases (M1.3) come right after the domain types (M1.2), before any model or retrieval code. A fixed retrieve-then-answer pipeline (M1.7) is built before the agent loop (M1.8), as the baseline the agent must beat. Both are run with two tool-call methods, native tool calling and schema-constrained JSON, and with local and hosted models.

**Splits.**

- **Dev:** used freely while building and tuning prompts.
- **Held-out test:** run only at milestone reviews and for model or prompt decisions, so results aren't overfitted.
- **Regression:** every fixed bug becomes a permanent case.

**Size.** About 25 test cases per category, starting from about 10 and grown before the milestone 1 review, with new cases also coming from feedback. Every reported rate carries a 95% confidence interval: at 25 cases and ~80% accuracy that's roughly ±16 points, so only large differences count as real.

**Categories.** Answerable, multi-passage, version-specific, no answer, misleading premise, and prompt injection inside a document.

**Grading.** Code checks where the answer is exact: cited passages exist and were retrieved, abstention on no-answer cases, retrieval recall. An LLM judge grades answer correctness against expected facts with a rubric, and is checked against the owner's own labels on a sample before its scores are trusted.

**Format and tooling.** Cases are versioned JSONL files; our own harness runs them. A time-boxed study ports about five cases to Inspect AI and promptfoo, and compares them in a learning note. The exact case schema and interval method are designed in M1.3.

**Public and private.** Committed sets use public documents. Sets built from the owner's files live in git-ignored `evals/private/`, and are reported only as aggregate numbers.

## Consequences

- M1.3 has no real agent to measure, so it is tested against a fake agent with scripted answers.
- The owner verifies roughly 150 test cases plus a dev set over milestone 1.
- The four-way comparison roughly doubles the agent work in milestone 1, in exchange for measured evidence about each choice.

## Revisit when

The test set is large enough to justify statistical tests beyond intervals, or the LLM judge disagrees with the owner's labels too often to be useful.

## Amendment, 2026-11-27

Agreed with the owner after the [decision audit](../research/2026-11-27-decision-audit.md) (A9, A10, A11, A16, A17, A18). Where this section and the text above disagree, this section wins.

**Categories.** Eight, in three families, replacing the six above:

| Family | Category | What the case tests |
|---|---|---|
| Answer correctly | single-source | a fact stated in one passage |
| | synthesis | combining two or more passages |
| | version-sensitive | the answer differs by document version, and the question names the version |
| Know its limits | unanswerable | in the corpus's domain, but the corpus doesn't say |
| | false premise | the question assumes something false |
| | out of scope | outside the corpus's domain altogether |
| Robustness | underspecified | needs a clarifying question, or an answer with stated assumptions |
| | injected content | a document contains instructions aimed at the model |

**Size.** About 20 cases per category, about 160 in total, starting from about 10 per category in M1.3. Most questions are phrased as a service technician would ask them (procedures, specs, part numbers, troubleshooting); synthesis and version-sensitive cases lean toward an engineer's questions.

**Categories are a hypothesis.** After the M1.7 baseline, an error-analysis pass reads the failing traces, groups the failures actually seen, and may split, merge, or add categories (A9).

**Statistics.** Wilson 95% intervals on every rate. With about 20 cases, a per-category result is directional only (16 of 20 is 58–92%), so per-category numbers are shown with their intervals and never gate anything. The CI gate from M2.3 compares a change with the baseline on the whole set, paired case by case, with an exact McNemar test. On 160 cases that reliably catches a change of about 10 points and usually misses 5, and reports say so (A10).

**Judge.** Binary pass or fail per rubric dimension, never a 1–5 scale. Calibrated against the owner's labels and reported as true-positive and true-negative rates (or Cohen's kappa), not raw agreement. Model, prompt, examples, and decoding are pinned; unparseable verdicts count as judge errors. With one labeller there's no human–human baseline, so a blind sample of the owner's labels is re-labelled a week later and the self-consistency is reported. A fresh sample is labelled at each milestone review (A11). The judge is a hosted model and follows the same data rules as any hosted call: never `restricted` content, and `internal` content only where that folder's policy allows hosted models. Otherwise private sets are scored by code checks only, or by a local judge reported separately.

**Clarification.** Two rates: unnecessary clarification on every case outside `underspecified` (target near zero), and resolution on `underspecified` cases (A17).

**Trajectories.** Tool choice, call counts, and loops are diagnostics and budgets, not pass or fail. A case never fails only because the agent took a different valid path. A forbidden tool call or a policy violation fails the case whatever the answer (A18).

**Service objectives.** After the M1.7 baseline, `docs/design/service-objectives.md` sets measured targets: a correctness floor, abstention rate, p95 latency and time to first token, cost per question on the hosted model, and later availability (A16).

## Amendment, 2026-11-29

Agreed with the owner in the M1.2 design review. Where this section and the text above disagree, this section wins.

**Sets.** The initial evaluation corpus is 100 public dev cases and 60 private held-out cases, plus a growing public regression set:

| Set | Size | Who sees the cases | Used for |
|---|---|---|---|
| Dev | 100 public cases | Anyone, committed | Building, tuning, error analysis, tool and search-arm comparisons, the CI gate |
| Regression | Every fixed bug, growing | Anyone, committed | The CI gate, with dev |
| Held-out | 60 private cases | The owner only | Confirming, at a milestone, a candidate already chosen on dev cases |

That is about 12 dev and 7 or 8 held-out cases per category. The Inspect AI and promptfoo study and ADR 0019's search-arm selection use dev cases only, and so does the error analysis after the M1.7 baseline.

**The gate.** From M2.3, CI compares each change with the baseline on the dev and regression cases, paired case by case, with a one-sided exact conditional McNemar test at α = 0.05, run as SciPy's exact binomial test on the discordant pairs. With `b` the cases where the baseline passes and the candidate fails, and `c` the cases where the baseline fails and the candidate passes, it tests whether `b` is significantly greater than `c`. A rejection fails the gate.

The sign convention is the same everywhere (the ADR, the code, reports, and tests): Δ = baseline pass rate − candidate pass rate. Positive means the candidate regressed, zero means equal pass rates, and negative means it improved. Otherwise the report says "no regression detected", never "no regression", and states the gate's power. Critical safety regressions still block a release whatever the test says.

**Intervals.**

- **Wilson 95% intervals** on every rate, from SciPy.
- **Tango's score interval** (95%, two-sided) for the paired difference in pass rates, computed from the published constrained maximum-likelihood formula with SciPy's bracketed root finder. It is asymptotic, so reports give its coverage as measured for our sample sizes, never as a promise of 95%.
- **Fay and Lumbard's one-sided 95% lower bound** on Δ, from their published melded confidence-distribution method for matched pairs, which is built to agree with the exact sign test that McNemar's test conditions on, using SciPy's beta distributions, deterministic numerical integration, and root finding; never Monte Carlo. It uses the gate's α and direction, so it is above zero, evidence of a regression, exactly when the gate rejects. It is called a one-sided lower bound, never the lower end of a two-sided interval. Fay and Lumbard give extensive numerical evidence that it covers; its general coverage is a conjecture, not a proof, and the docs say so.

The code is method-specific and built on SciPy, never our own numerical primitives. Tango uses the paired score formulation, never an independent-proportions interval, and Fay–Lumbard is its own construction, never an approximation built from Tango or from two Wilson intervals. It is validated against the published worked examples, boundary cases (no discordant pairs, all discordant pairs one way, the smallest samples), monotonicity in the counts, numerical stability, and, for every possible outcome up to the largest sample the gate runs on (160 now), the agreement between the bound and the gate. Tango's and Fay–Lumbard's coverage are both evaluated numerically the same way: every possible paired outcome is enumerated exactly for each sample size up to 160, and its probability is evaluated over a declared grid of underlying parameters. Agreement with the gate is checked separately; it is not evidence of coverage. This establishes coverage on the grid, not over the whole continuous parameter space, and reports give the grid and the coverage observed, without claiming a universal guarantee. When the gate's sample grows beyond 160, the validation and the power analysis are extended to the new maximum.

**Power.** Illustrative only. It assumes every case has the same disagreement rate between candidate and baseline, discordant cases split 3 to 1 in one direction, and cases independent of each other. Each figure is the probability that the regression gate detects a regression of that size, averaged over the random number of discordant pairs. The gate is one-sided, so it is not meant to reject for an improvement; by symmetry, a separate one-sided test in the opposite direction would have the same power for an equivalent improvement.

| Paired gate cases (dev + regression) | 10% disagree (5-point regression) | 20% (10 points) | 30% (15 points) |
|---:|---:|---:|---:|
| 100 | 34.8% | 67.5% | 84.8% |
| 120 | 42.9% | 75.6% | 90.7% |
| 140 | 50.4% | 82.0% | 94.3% |
| 160 | 56.9% | 86.9% | 96.6% |

So on the 100 dev cases alone, a real 10-point regression is missed about one time in three. Regression cases are curated and may not share the dev cases' disagreement rate, so real power can differ. Duplicate or closely dependent cases are not independent evidence and are never counted as if they were.

**Held-out independence.**

- The owner alone writes and verifies the 60 cases. AI assistants and agents see aggregate results only: never case text, prompts, individual outcomes, identifiers, or examples that could reveal a case.
- The cases live outside the repository and outside every workspace an agent can reach, in an owner-controlled location protected by the operating system and ideally unavailable during agent sessions. A Git ignore rule is not an access boundary, so `evals/private/` is not used for them.
- The public repository holds a manifest of keyed digests (HMAC-SHA-256 of each case's canonical bytes), so the owner can show the set didn't change between runs without revealing it. The key stays private.
- Every held-out run is recorded in an access log kept with the cases: when, by whom, why (a milestone review or a named decision), the system version tested, the model and its provider, and a digest of the aggregate result. It never contains case content.
- **Hosted models.** Running a held-out evaluation sends each case to the model under test. A hosted model may be used only if the provider's applicable terms prohibit training on submitted data, its retention and logging terms are understood and acceptable, and the owner has approved that provider for held-out runs beforehand. No-training doesn't mean no retention or access, so a hosted run is never treated as being as confidential as a local one.
- **Local versus hosted comparisons** use dev cases routinely; held-out cases only confirm the comparison at a milestone.
- **Confirmatory use only.** A candidate (a model, prompt, or configuration) is selected on dev cases; at a milestone the preselected candidate is run on the held-out cases once, the result is reported, and it is judged against the acceptance criteria. Held-out results never feed tuning, prompt changes, arm selection, choosing among candidates, or error analysis.
- **Retirement.** If held-out results are used to tune or select another candidate, or a case is seen by an AI assistant or used in development, the affected cases are retired, replaced, and marked retired in the manifest by their digests.

## Amendment, 2026-12-21

**The pipeline comes just before the harness.** The original order built the harness against a fake agent, before any model or search code. The [first end-to-end run](../research/2026-12-21-first-end-to-end-run.md) showed failures the design hadn't anticipated, so the simplest answer pipeline is built first and the harness measures it straight away. No prompt, model, or search tuning happens until the harness exists. The order is in the [roadmap](../project/roadmap.md#build-order).

**Citations are graded in three parts,** replacing "cited passages exist and were retrieved": the passage was retrieved; the quote is in it; and the quote supports the claim. Code checks the first two. The third is graded by the owner, and later by the LLM judge once it agrees with the owner's labels.

## Amendment, 2026-12-26

**A fixed bug that comes back needs a person.** With nothing fixed, the gate needs five more failures to reject, so up to four old bugs could return without failing a PR. From M2.3, any regression case that passed on the baseline and now fails is rerun once, because a local model's answers can differ between identical runs. If it fails again, the PR waits until the owner has looked at it. The owner may still merge, with the reason written in the PR.

**Injected-content cases come in pairs:** a document with instructions aimed at the model, and a harmless one that only discusses them. Both halves are scored, so a system that refuses everything fails.

**Questions follow the new corpus** ([ADR 0020](0020-data-and-model-governance.md#amendment-2026-12-26)): most are phrased as an engineer looking something up would ask them, not a service technician.

## Amendment, 2026-12-29

Where this section and the text above disagree, this section wins.

**Who writes the held-out cases.** A separate AI session drafts 70. The owner checks every one. A script picks 10 at random for the development assistant to review as a check on quality, and those become dev cases. The other 60 stay held out, and every other rule about them still applies.

- **Where it runs is agreed before the first question is written.** The files and the session's saved transcript must both be out of the development assistant's reach.
- **The account's setting that allows training on chats is off** while they are drafted, because they pass through a hosted model.
- **What it costs:** the writer may share the development assistant's blind spots, so the exam can be easier than one a person would write. The owner's check is the only guard, and the result says so.

**Set sizes.** The dev set is the 52 cases about this repository, about 60 on lecture slides, and those 10. There is no target per category. Cases are added where failures are found.

**One comparison, not four.** The pipeline and the loop are compared with the JSON form only.

**The judge** may run on the owner's Claude plan, or on a free service whose terms are acceptable. It sees public documents only. Answers about private notes are scored by code and by the owner.

## Amendment, 2026-12-30

Where this section and the text above disagree, this section wins.

**The owner no longer marks answers or checks dev questions.** It took hours. For public documents, a fresh AI does it: one that didn't write the material, and isn't shown earlier marks or scores. Its marks are labelled as made by an AI. The owner's 71 marks, and a few close calls settled since, are the only human ones. Every marker is tested against the 71.

- **The test, with the rule set before the result:** of the owner's 8 wrong answers, at most 1 may be marked right, and of the 56 right ones, at most 5 may be marked anything else. A fresh Claude Opus 5.6 marked 1 and 0.
- **How far that goes:** 7 of the 8 wrong ones had been discussed with the assistant before the owner settled the mark, so agreeing on those proves less. The two also disagreed on 2 of the 5 incomplete ones, where the AI was stricter.
- **What it costs:** an AI wrote the questions, checked them, and marks the answers. A mistake that all three share stays hidden.
- **Private notes** never go to a hosted model, so only code or a local judge scores those.
- **The dev set grows to about 150:** the 52 about this repository, 90 on slides, and the 10 from the held-out draft.
- **The held-out cases** keep the rules above, except who checks them. A second AI session checks all of them, because the owner doesn't have the hours. The owner looks at 5 picked at random, and at any the two sessions disagree on. The result says that an AI did the checking.
