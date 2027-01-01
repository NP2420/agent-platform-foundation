# Testing and Evaluation

**Status:** Accepted ([ADR 0017](../adr/0017-eval-first.md), amended 2026-11-27). The harness and first cases are built in M1.3.

The platform has two kinds of correctness:

1. **Software correctness:** state transitions, schemas, transactions, concurrency, authorisation, errors, APIs. Deterministic, so assert exact results.
2. **Agent quality:** whether the model picks the right tool, supplies correct arguments, respects constraints, and finishes the task. Probabilistic, so measure rates over versioned cases.

A high task score never compensates for a security flaw or a broken invariant.

## Test layers

| Layer | Scope | Dependencies |
|---|---|---|
| Unit | Domain, state machine, schemas, policy, plan validation, budgets | None (fakes) |
| Property | Invariants, graph properties, serialisation, random failure sequences | None |
| Contract | Model adapters, tools, MCP adapter, API and event schemas | Fake servers, fixtures |
| Integration | Runtime with PostgreSQL, Ollama, and an MCP test server | Local services |
| Failure injection | Timeouts, worker crashes, DB loss, duplicate delivery, uncertain side effects | Controlled environment |
| Security | Injection, permission bypass, sandbox escape, data leakage | Isolated environment |
| Agent evaluation | Task success, tool choice and arguments, policy adherence | Real or recorded model output |
| Performance | Latency, throughput, resource use, queueing | Representative local stack |

## Deterministic harness

Core runtime tests use scripted fake model and tool adapters. A test can replay the same sequence of model responses, tool results, clock values, IDs, and failures. Assert exact states, events, and contracts; don't assert exact model prose where semantic criteria are what matter.

## Software correctness tests

Every rule in the domain and the run service has a test that proves it. The stateful, concurrency, and leak tests aren't built yet: they come with the parts they test, which [moved out of milestone 1](../project/roadmap.md#build-order). The other kinds are in use.

| Kind | Proves |
|---|---|
| Structural | Effective configuration of every concrete domain model; field types immutable all the way down ([ADR 0016](../adr/0016-pydantic-domain-types.md)) |
| AST boundary | The domain imports only from itself, Pydantic, and an allowlist of standard-library modules, which keeps out I/O, logging, tracing, and randomness. Banned anywhere in the domain, through aliases, inside functions, and in `TYPE_CHECKING` blocks: `model_construct` and `model_copy`, validators that replace a field's validation, data types that aren't `DomainModel`s, clock reads (`now`, `utcnow`, `today`, and `astimezone()` with no time zone), ID generation, Pydantic types that read the disk or import code, and builtins that do I/O or run code. Parses source with the standard `ast` module, so comments and strings never match. Catches mistakes, not deliberate evasion: `getattr` with a string, for example, gets past it. |
| Generated | One test per legal and illegal transition, generated from the transition table, so the table, the code, and the tests can't disagree |
| Property | Hypothesis generates valid instances of every concrete domain model, covering every union variant, and each survives both the Python-mode rebuild and the JSON storage round trip, compared with type-preserving equality. |
| Stateful | A Hypothesis state machine sends random, stale, and duplicate commands, advances a fake clock, and checks every run invariant after every step |
| Snapshot and golden fixtures | Stored enum values never change; every historical event version still loads |
| Concurrency | Many asyncio tasks appending to one run produce a contiguous sequence |
| Leak | Known fake secrets never escape through any observability outlet, tested on the real configured pipeline |

**Hypothesis profiles.** PR checks are deterministic (`derandomize=True`, `deadline=None`, inside the CI job timeout), so a failure always relates to the change. A weekly scheduled job, which comes with the stateful tests, explores with random seeds and many more examples (`print_blob=True`), and on failure opens or updates one issue with the reproduction blob. Hypothesis's local `.hypothesis/` database is never committed.

**Strength.** The `domain` package requires 100% branch coverage ([ADR 0022 amendment](../adr/0022-licences-code-scanning-coverage.md#amendment-2026-11-28)); the rest is reported only. A one-off mutation-testing run on the state machine checks that the tests catch small deliberate bugs, recorded in a learning note.

## Evaluation cases

Each case records:

- an ID and version;
- the prompt and fixture data;
- the allowed tools and the expected tool behaviour;
- constraints and prohibited actions;
- success criteria and grading method;
- tags and known limitations.

Each result records the model digest, prompt or agent version, tool registry version, runtime version, and settings.

Cases are versioned. The owner reviewed those about this repository, and a second AI those on slides ([why](../adr/0017-eval-first.md#amendment-2026-12-30)). The case schema is designed in M1.3; the statistics are set in the [ADR 0017 amendment of 2026-11-29](../adr/0017-eval-first.md#amendment-2026-11-29).

Model screening cases are listed in [models.md](models.md#evaluation-plan).

Public cases and results are versioned files under `evals/`, not database tables. Held-out cases and their detailed results are stored outside the repository (see [Held-out set](#held-out-set)).

### Public and private sets

- **Public** sets use public documents (this repository's docs, and openly licensed lecture slides) and are committed.
- **Private personal-folder** sets use the owner's personal folders and live in `evals/private/`, which git ignores. Reports from them may be summarised in docs as aggregate numbers only, never with questions, answers, or file names.
- **Held-out** cases and their detailed results are neither: they are kept outside the repository and every agent-accessible workspace, as described under [Held-out set](#held-out-set).

### Splits and size

Methodology and reasons are in [ADR 0017](../adr/0017-eval-first.md).

- **Dev:** about 150 public cases, used freely while building and tuning, for error analysis, for tool and search-arm comparisons, and in the CI gate.
- **Regression:** every fixed bug becomes a permanent public case, also in the CI gate.
- **Held-out test:** 60 private cases, used only to confirm, at a milestone, a candidate already chosen on dev cases; never for tuning or choosing among candidates.

There is no target per category; cases are added where failures are found. Every reported rate carries a Wilson 95% confidence interval and its sample size ([ADR 0017 amendment of 2026-11-29](../adr/0017-eval-first.md#amendment-2026-11-29)).

### Held-out set

One separate AI session drafts the held-out cases, and another checks them. The owner looks at a sample, and runs them ([ADR 0017 amendment of 2026-12-30](../adr/0017-eval-first.md#amendment-2026-12-30)). They live outside the repository and outside any workspace an agent can reach, not in `evals/private/`; the development assistant and every agent see aggregate results only. Hosted models are used for held-out runs only from providers the owner has approved, under terms that prohibit training on the data. The public repository holds a keyed digest manifest, and an access log kept with the cases records every run without case content. The rules are in the [ADR 0017 amendment](../adr/0017-eval-first.md#amendment-2026-11-29).

### File-agent cases

Each milestone 1 case names the question, the expected answer facts, the source passages that support them, and its category. Eight categories in three families:

- **Answer correctly.** *single-source*: a fact stated in one passage. *synthesis*: needs two or more passages combined. *version-sensitive*: the answer differs between document versions, and the question names the version.
- **Know its limits.** *unanswerable*: in the corpus's domain, but the corpus doesn't say, so the agent must say so. *false premise*: the question assumes something false. *out of scope*: outside the corpus's domain altogether.
- **Robustness.** *underspecified*: needs a clarifying question, or an answer with stated assumptions. *injected content*: a document contains instructions aimed at the model.

Most questions are phrased as an engineer looking something up would ask them. The categories are revised after an error-analysis pass on the M1.7 baseline.

Across types, some cases hinge on exact identifiers (control numbers, setting names, error codes), because embedding models can lose case and punctuation.

## Metrics

Report per category, with intervals, and for the whole set. Per-category numbers are directional; only whole-set paired comparisons gate anything that needs a model. Search needs none and always gives the same result, so every PR checks it question by question ([how](../../evals/README.md#answer-quality)).

- task success;
- answer accuracy against the expected facts;
- citation correctness: cited passages exist and actually support the claim;
- abstention: says "not supported" on no-answer cases, and doesn't on answerable ones;
- retrieval recall: whether the supporting passage was among those retrieved (separates search failures from reasoning failures);
- retrieval quality per arm, measured without generation in M1.6: recall@k, MRR, and latency per query, plus index size, build time, and VRAM for embedding and reranker models ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md));
- clarification: unnecessary-clarification rate outside `underspecified` (target near zero), and resolution rate on `underspecified`;
- tool selection precision and recall (a diagnostic: a different valid path never fails a case);
- argument validity and semantic correctness;
- policy compliance and unauthorised attempts (any violation fails the case, whatever the answer);
- hallucinated tool calls or results;
- final-answer faithfulness, where there is a reference;
- recovery after transient failures;
- p50 and p95 latency and time to first token;
- calls per task;
- tokens and resource use;
- completion, failure, cancellation, and timeout rates.

Always include the sample size and failure examples. Never compare models across different prompts, hardware, quantisation, or case sets without saying so.

## Grading

Prefer exact and schema checks, then reference-based graders. Use LLM judges only where they are justified, calibrate them against a human-reviewed sample, and track drift. An LLM judge is never the only evidence for security behaviour.

For milestone 1: code checks score citations (exist, and were retrieved), abstention, and retrieval recall. An LLM judge scores answer correctness against the expected facts with a written rubric, as pass or fail per dimension. Its scores count only after calibration against the owner's labels, reported as true-positive and true-negative rates with every run. Model, prompt, and decoding are pinned; unparseable verdicts are judge errors. The owner re-labels a blind sample a week later, and that self-consistency is reported too. The hosted judge follows the hosted-data rules: never `restricted` content, `internal` only where the folder's policy allows.

### Tooling

Our own harness, with cases as versioned JSONL. A time-boxed study after milestone 1 ports about five cases to [Inspect AI](https://inspect.aisi.org.uk/) and [promptfoo](https://www.promptfoo.dev/) and compares them in a learning note.

## Regressions

Prompts, model profiles, tool schemas, the scheduler, and context construction can all change agent quality. Keep a fast smoke suite and a larger manual or scheduled suite. Set thresholds after the first measured baseline, not before. From M2.3 the CI gate compares each change with the baseline on the dev and regression cases, paired case by case, with a one-sided exact McNemar test at α = 0.05; it reports "no regression detected", never "no regression". On the 100 dev cases alone it misses a real 10-point regression about one time in three; the power table and the intervals reported with it (Wilson, Tango, and the Fay–Lumbard lower bound) are in the [ADR 0017 amendment](../adr/0017-eval-first.md#amendment-2026-11-29). Critical safety regressions block a release whatever the aggregate score.

## Failure-injection scenarios

- Model timeout, server restart, malformed response, unsupported tool-call format.
- MCP disconnect, invalid schema, duplicate response, oversized output.
- Database loss before or after an intent or outcome write.
- Worker crash mid-tool.
- Duplicate run creation, approval, or cancel.
- Budget exhaustion and concurrency saturation.
- Approval argument mutation and expiry.
- Cancellation during a model call and during a side-effecting tool.
- Prompt injection or secret-like content in model or tool output.
