# Development Roadmap

Milestones deliver one capability end to end, measured. Phases are the build steps inside them, numbered per milestone (M1.3 is milestone 1, phase 3), so adding a phase never renumbers another milestone. A phase ends when its exit gate is met, not when code exists. Milestones are sized by scope, not by time estimates.

## Status

This table is the single place that tracks project status.

| Item | Status | Notes |
|---|---|---|
| Phase 0: host and container environment | Done | [Environment baseline](../research/2026-11-25-environment-baseline.md). Revisit if the host changes. |
| Phase 0: inference topology | Done | Windows-hosted Ollama over WSL mirrored networking ([ADR 0010](../adr/0010-windows-hosted-ollama-initial-deployment.md)) |
| Phase 0: local model screening | Done for now | T1–T4 pass for both 4B models. To 32K context, Nemotron stays fully on GPU; Qwen3 4B only to 8K. See [benchmarks](../research/2026-11-25-ollama-model-benchmarks.md). Quality comparison continues in the milestone 1 eval set. |
| Phase 0: goal and scope | Done | Agreed 2026-11-26: [charter](charter.md), ADRs [0011](../adr/0011-file-agent-reference-use-case.md)–[0013](../adr/0013-pull-request-workflow.md) |
| Repository setup | Done | Public on GitHub, Apache-2.0, noreply authorship, `master` protected by a ruleset, secret scanning with push protection. Supply chain and releases ([ADR 0021](../adr/0021-supply-chain-and-releases.md)), licence and code scanning ([ADR 0022](../adr/0022-licences-code-scanning-coverage.md)), and link checks ([ADR 0023](../adr/0023-docs-layout-and-link-checks.md)) are live. |
| **Milestone 1** | In progress | M1.1 done. Agreed decisions recorded (2026-11-27), as amended by the [decision audit](../research/2026-11-27-decision-audit.md). M1.2 design agreed 2026-11-28 and recorded in docs PRs D1 to D4. C1 and C2 done. Reordered 2026-12-21 around a working answer first ([build order](#build-order)). Steps 1 to 4 done; the owner checked the first 40 cases on 2026-12-26. Steps 5 and 6 planned again on 2026-12-29 ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md)). Step 5 measured ([results](../research/research-log.md#2026-12-30-step-5s-measurements-on-lecture-slides)): all [8 parts](#m16-corpus-extraction-and-search) have run. Step 6 started with reading the failures. |

**Next steps**

[Step 4](#build-order), in this order:

1. The [rule for what counts as winning](../design/service-objectives.md#when-the-agent-loop-becomes-the-default), and a [trial](../research/research-log.md#2026-12-28-can-the-local-model-search-again) of whether the local model searches again sensibly. Done.
2. The [threat model](../design/security.md#prompt-injection), done, and the first injected-content cases. Done: [one attack of four worked](../research/research-log.md#2026-12-28-the-agent-loop-against-the-pipeline).
3. The loop with one tool, search, and its limits. Then the comparison with step 1 on the same cases. Compared: [the pipeline stays the default](../research/research-log.md#2026-12-28-the-agent-loop-against-the-pipeline). The time limit, Ctrl+C, and saving the exact model and settings with each run are done.
4. Reading documents safely: only visible files inside the chosen folder, checked once each is open. Opening whole files, risk tiers, and the rest of the tool platform [moved out](#build-order), because [they would fix almost nothing now](../research/research-log.md#2026-12-28-would-opening-whole-files-help).

Before step 5: the answer form and the quote check. [Better search alone would hardly help](../research/research-log.md#2026-12-28-how-much-could-better-search-help) on today's questions, because half of what still fails is a right answer marked as something else. Quoting a table's header with one of its rows is accepted now. A third choice on the form, for a question that assumes something wrong, [made things worse](../research/research-log.md#2026-12-28-a-third-choice-on-the-answer-form), so the form stays. A newer model of the same size [didn't win](../research/research-log.md#2026-12-28-is-a-newer-model-of-the-same-size-better), so Qwen3 4B stays too. Whether a bigger model does better is still to be tested.

Steps 5 and 6 were planned again on 2026-12-29 around lecture slides ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md), [why](../research/research-log.md#2026-12-29-are-steps-5-and-6-the-right-plan)). `agent ask` reads PDF and PowerPoint since 0.3.0, and names the page or slide. Step 5 is measured: keyword search stays, and the two biggest problems are going along with a false question and quotes. Next, in step 6, are fixes for those, each against a rule written first, and the bigger models at Purdue.

The [learning note for steps 1 to 3](../learning/steps-1-to-3-cited-answers.md) replaces separate notes for M1.1, M1.3, and M1.7. The [note for step 4](../learning/step-4-the-agent-loop.md) covers M1.5 and M1.8, and the [note for step 5](../learning/step-5-lecture-slides.md) covers M1.6.

Carried over from model screening, for M1.3 and M1.4: rerun the thinking-on context test with `--num-predict 512`; record Ollama's flash-attention and KV-cache settings; rerun the one stalled Nemotron row.

## Working cycle

For each chunk ([CONTRIBUTING.md](../../CONTRIBUTING.md)):

1. **Read:** the phase reading, before the phase starts.
2. **Design:** types, signatures, failure semantics, and planned tests, with options. The owner approves before code.
3. **Implement** on a branch: one concept per PR, about 300 lines at most.
4. **Verify:** tests and evals run; actual output recorded. Before a run that decides something, the assistant explains it, and the owner runs it.
5. **Explain back:** the owner explains the design; gaps get discussed.
6. **Merge:** the owner squash-merges once CI passes.
7. **Record:** specs, ADRs, research log, and this table updated in the same PR; a learning note at the end of each phase.

## Milestone 1: cited answers from the CLI

**Delivers:** a question from the CLI or a local web page → real runtime → search over approved folders → an answer citing file and section or slide, or "not supported by the documents". Built eval-first ([ADR 0017](../adr/0017-eval-first.md)): a fixed pipeline and an agent loop, compared on the same eval set, with local and hosted models.

### Build order

Changed 2026-12-21, after the [first end-to-end run](../research/2026-12-21-first-end-to-end-run.md): a working answer comes first, and each later piece is added to something that runs. The phases below still define the scope; this table sets the order. Every step ends with something that can be run and shown.

| Step | Builds | Working result | Owner's part | From |
|---|---|---|---|---|
| 1 | Keyword search over Markdown, an Ollama adapter behind a port, answers with checked quotes, a CLI | `agent ask "..."` gives a cited answer or declines | Search ranking, the evidence check | M1.4, M1.6, M1.7 |
| 2 | Case format, scoring, a report, and the first 40 dev cases | One command scores step 1 on two models | The scoring rules; verifies every case | M1.3 |
| 3 | The state machine (C2b, C2c) and the event log (C3), with the domain types they need (C6) | Every answer leaves a saved run history that can be replayed | State machine and transitions | M1.2 |
| 4 | The agent loop, budgets, cancellation, and the threat model with the path allowlist | The agent decides what to search, compared with step 1 on the same cases | The loop | M1.5, M1.8 |
| 5 | PDF and PowerPoint reading, a question set on slides, fairer grading, and a comparison of three kinds of search | `agent ask` answers from lecture slides and names the slide; a one-page search report | The symbol fix, running each comparison | M1.6 |
| 6 | Fixes for what fails most, a bigger free model, a local web page, the held-out exam | The milestone 1 report, a demo, and a release | Choosing the fixes, running the held-out exam, looking at a sample of it | M1.4, M1.9 |

The assistant writes the code, and the owner does the parts in the fourth column, reviews everything, and runs the tests that decide something ([ADR 0013](../adr/0013-pull-request-workflow.md)).

A run's events record the time spent in each stage: search, model load, reading the prompt, and writing the answer. `agent show` prints them. Eval runs still measure only the total for each question, without loading the documents.

Also from step 3, the owner copies saved questions into a list for new cases, some picked at random and not only the bad ones: about every ten new questions, and always before the 90 days are up. All 40 cases so far were written for the test, not asked by someone who needed the answer. Only questions about public documents can become dev cases, and none can become held-out cases, because saved runs sit where assistants can read them.

Qwen3.5 4B was tried on 2026-12-26 against a rule set beforehand. In each of three runs it passed 31 of 40, against 27 for Qwen3 4B, with 5 cases fixed and 1 broken; the rule needed 7 fixed. It [didn't win on 52 questions](../research/research-log.md#2026-12-28-is-a-newer-model-of-the-same-size-better) on 2026-12-28 either, with 5 fixed and 4 broken. It is recorded as not shown to be better. Its next test is a different one: reading slides as images, in step 5.

**Moved out of milestone 1,** with their designs unchanged, because nothing in it uses them yet:

| Piece | Moves to | Why |
|---|---|---|
| C4: approvals and interactions | M3.2 | Milestone 1 only reads files |
| C5: keyed digests and content records | M2.1 | They protect content in PostgreSQL, which arrives then; until then runs are saved to [local files](../adr/0024-run-history.md#amendment-2026-12-25) |
| C7: OpenTelemetry and the full facade | M2.3 | One process until then; the saved run history is enough |
| C8: service-level concurrency | M2.1 | One user and one process until then |
| The hash-chained audit log | M2.1 | It moves into PostgreSQL then anyway |
| The `read_file` tool | Step 6, if at least five failed cases need more of a file that search already found | [At most two do now](../research/research-log.md#2026-12-28-would-opening-whole-files-help). The model then picks a passage by number, never a path |
| The tool registry, policy checks, and risk tiers | M4.1 | Search is the only tool, and it can only read. The first tool that writes needs all three, before it can run |
| Classification | Step 6, before the product sends a passage to a hosted model | A folder is public or it isn't. More levels come with folder grants |
| PostgreSQL, pgvector, and pg_textsearch | M2.1 | One user and one process until then ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md)) |
| The always-blocked list | M1.6, with the first new file type. Built, by file name; patterns a user sets come with folder grants (M3) | Hidden files and other file types were already left out, which covers most keys and credential files |

### M1.1: Repository and toolchain — done

Python 3.15, uv, Ruff, Pyright, pytest, CI, pre-commit ([ADR 0014](../adr/0014-python-toolchain.md), [ADR 0015](../adr/0015-pyright.md)).

### M1.2: Domain types, run state machine, and run history

Pydantic domain types under the rules in the [ADR 0016 amendment](../adr/0016-pydantic-domain-types.md#amendment-2026-11-28), with typed IDs ([architecture](../design/architecture.md#identifiers)). The run state machine with typed endings and the transition table as data: six of the [eight states](../design/runtime.md#run-lifecycle) now, and the two waiting states with C4. An append-only per-run event log, with content in separate records; step records are views of it, the unit of later recovery ([ADR 0018](../adr/0018-durable-execution-decided-in-m2.md)). A minimal run service: create a run, apply transitions, record interactions, append events atomically under a per-run lock, and log and trace through a safe facade ([observability spec](../design/observability.md)). No model calls, tools, MCP, or database.

The planned PRs, each about 300 lines. The [build order](#build-order) decides when each C PR is built and which ones left milestone 1.

| PR | Contents |
|---|---|
| D1 | Domain types and IDs: ADR 0016 and 0022 amendments, identifiers, test strategy, this plan |
| D2 | Run lifecycle: states, endings, transitions, deadlines, cancellation, interactions, races (runtime spec); approval denial returning to `RUNNING` in the architecture's run diagram |
| D3a | Run history, [ADR 0024](../adr/0024-run-history.md): the event log as the authority, appends and interactions, envelope, content records and HMAC key lifecycle, versioning, budget-derived limits, the public-event projector before SSE; content cleanup and storage (data model); proposal, intent, and outcome recording and approval flows (architecture); limit settling, approval binding and batches, steps versus attempts, and recovery (runtime); API alignment |
| D3b | Observability spec: the safe facade, the processing order, span exception settings, the six leak tests, and exact stored bytes for audit records |
| D4 | Eval methodology, ADR 0017 amendment: an exact one-sided McNemar gate on 100 public dev cases plus every regression case, with power recalculated for that size; Tango and Fay–Lumbard intervals; 60 private held-out cases with access controls, an access log, and a keyed digest manifest in the public repo; the held-out independence rules; the Inspect AI and promptfoo study and ADR 0019's arm selection on dev cases only |
| C1 | Foundations, in three PRs. C1a: dependencies, `DomainModel` and its configuration test, UTC datetimes, Hypothesis profiles. C1b: IDs and canonical parsers. C1c: `Clock` and `IdFactory` with fakes, and the AST purity test |
| C2 | State machine: the field-type structural test, enums, lifecycle union, transition table, generated tests, domain coverage gate |
| C3 | Event log: envelope, the event-type inventory (internal unless marked public), all-or-nothing batch append, budget-derived limits and the reserve, projections, the public projector with a per-type field allowlist (tested to omit an unlisted field, including one added in a later payload version), golden fixtures and rollback tests, round-trip tests |
| C4 | Interactions, including approvals bound to the exact proposed call, and the Hypothesis state machine, with the weekly exploration job |
| C5 | Content records: digests, HMAC with the key file and check value, six-field integrity check, size limit, orphan cleanup under the per-run lock |
| C6 | Remaining domain types: messages, tool calls, model results, errors, principal |
| C7 | Observability: structlog, OpenTelemetry, facade, pipeline, leak tests |
| C8 | Run service: settling when a deadline or hard budget is reached with work in flight, the deadline check serialised with cancel, and service-level concurrency, staleness, isolation, and leak tests |

Then a learning note on a one-off mutation-testing run against the state machine.
**Exit:** every rule in the design has a passing test, including generated tests for every legal and illegal transition, the stateful invariants, and the six leak tests; the `domain` package has 100% branch coverage; terminal states never change.

### M1.3: Eval harness and first cases

Case format, dev / held-out test / regression splits, code-based scoring (citations exist, abstention, retrieval recall), confidence intervals, and a runner tested against a fake agent. The first ~10 cases per category, verified by the owner. The harness is typed package code in `src/agent_platform/evals/`; the top-level `evals/` holds data only, and the Phase 0 scripts move to `scripts/research/`. The Inspect AI and promptfoo study moved to [after milestone 1](#after-milestone-1-eval-frameworks).
**Exit:** one command runs the eval against the fake agent and writes a reproducible report.

### M1.4: Model adapters

Provider-neutral contract; Ollama, one hosted, and fake adapters; schema-constrained JSON; timeouts, bounded retries with jitter, normalised errors, per-call tokens, cost, and latency. Model registry with licences, and profiles pinned by digest. Recorded responses in CI; a live suite run in WSL. Prompts as versioned files. The hosted adapter is built for Purdue, and `agent ask --hosted` uses it for folders marked as public; Groq is the backup if Purdue goes away. The Phase 0 screening tests T1–T4, run by hand in PowerShell, become a scripted suite on the real adapter, and the reruns carried over from model screening run there.
**Exit:** contract tests pass on recordings and live against each real provider.

### M1.5: Threat model and safe reading

First the threat model (the OWASP Top 10 for LLM Applications 2026, the Top 10 for Agentic Applications 2026, and STRIDE). Next, the first injected-content cases, written before the agent gets any tools and in pairs: a document that carries an attack, and a harmless one that only discusses attacks, so refusing everything can't look safe. Passing them doesn't show the agent is safe; policy outside the model is what limits the damage. Then the path allowlist: only documents inside the chosen folder are read. The other pieces planned here moved out on 2026-12-28 ([build order](#build-order)).
**Exit:** path-escape and malformed-input tests pass; the paired injected-content cases are scored on the fixed pipeline. The other tests move with the pieces they check.

### M1.6: Corpus, extraction, and search

**First, the ceiling.** Before building embeddings or a reranker, give the model the correct passages directly and score the answers. That estimates the most that better search could gain with this model and prompt. If the gain is small, fewer search arms are built. Measured once on the 40 repo questions: [no gain](../research/research-log.md#2026-12-28-how-much-could-better-search-help). Repeated on lecture slides on 2026-12-30: [a gain of 6 of 80](../research/research-log.md#2026-12-30-step-5s-measurements-on-lecture-slides).

In this order. Each part is its own small design and PRs:

1. **Tidy the front door.** Correct the README, then release what already works.
2. **Prepare the code.** Search behind a port; one document loader for the app and the evals; words split so that accents, Greek letters, and names like C++ survive; passages prepared once, not for every question.
3. **Read PDF and PowerPoint,** with a document identity and page number on each passage, from a corpus manifest and fetch script ([ADR 0020](../adr/0020-data-and-model-governance.md)). The always-blocked list comes with it.
4. **Build the question sets.** 90 on public slides ([done](../../evals/README.md#public-slides)), drafted from a grid of question types and lectures, with about ten asked again in different words, because wording alone moves a search result between 2nd and 12th place. About 20 on the owner's notes, drafted by a local model and kept in `evals/private/`. A second AI checks the public ones ([why](../adr/0017-eval-first.md#amendment-2026-12-30)). Nobody has checked the ones on notes, so their results are practice only.
5. **Make the grading fair.** Split "wrong with no warning" from "right, but not quoted" ([done](../research/research-log.md#2026-12-30-answers-with-a-weak-quote), as far as matching words can). Add an LLM judge, on public documents only, and measure it against the owner's marks. The owner has marked 71 answers, 8 of them wrong.
6. **Measure the ceiling** on slides, as above.
7. **Compare three kinds of search** on finding the right slide ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md)), and 6 passages against 15 with the winner. The keyword check then runs on every PR, since it needs no model.
8. **Test slide pictures:** the same slides as text and as images, on Qwen3.5 4B.

**Exit:** a one-page report (recall@k, MRR, time, memory) and the chosen search recorded; answers name the slide; tests cover changed and deleted files, unreadable files, and page numbers.

### M1.7: Fixed pipeline baseline

Always search, then answer from the retrieved passages. Rejects answers that cite unretrieved passages. Measured on the eval set.
**Exit:** a baseline eval report for each model. The service objectives moved to [M1.8](#m18-agent-loop).

### M1.8: Agent loop

**Service objectives first.** Before the loop is scored, the [service objectives](../design/service-objectives.md) set a correctness floor, an abstention rate, and a time limit from the numbers step 2 measured.

**The rule comes first.** Before the first scored run, write down what the loop must do to replace the fixed pipeline as the default for answering questions: enough cases fixed for the number broken (one-sided exact McNemar, α = 0.05), no rise in misled answers, and a limit on time per question. The pipeline it is compared with gets the best passage count found so far, so the loop can't win only by seeing more text. If it doesn't win, the pipeline stays the default and the two are compared again in step 6 on the full dev set. The loop is built either way, because later milestones need it.

Read `licence-rules` and `database-and-model-server` closely. Search ranks one half of each question 1st and the other half 29th, so two searches might fix them. Searched for alone, the missing half ranks between 2nd and 12th depending on the wording.

The model decides when and what to search. Bounded loop, context assembly, hard budget caps on by default, run events, cancellation through `CANCELLING`, and concurrent tool calls under a fixed cap.
**Exit:** tests cover completion, multi-turn runs, malformed responses, budget exhaustion, timeouts, and cancellation; an agent eval report.

### M1.9: CLI, feedback, comparison, and review

In this order:

1. **Read the failures.** The owner reads about 30 answers and notes the first thing that went wrong in each. Then they are grouped into causes. Question types are added where things break, not to fill equal categories.
2. **Fix the biggest one or two causes,** each against a rule written first. This includes the retest owed to the one-line prompt change for questions that assume something wrong.
3. **Try a bigger free model** on public slides: Purdue's service first, Groq second. It needs waiting and bounded retries, because free services limit requests. Report quality, time, and what it would cost if paid for.
4. **Pipeline or loop,** compared once on slides. Native tool calls are left out: the local model [almost never searched again](../research/research-log.md#2026-12-28-can-the-local-model-search-again) with them.
5. **A local web page** beside the CLI (FastAPI and plain HTML): ask, see the answer and its quotes, open the slide, and mark the answer good or bad. Bad ones become draft cases. It listens on this computer only and refuses requests addressed to any other host. Model output, quotes, and file names are escaped, and links in them are never live.
6. **The held-out exam,** run once by the owner, who shares only totals ([ADR 0017](../adr/0017-eval-first.md)).
7. **Ship it:** the system card, a short recorded demo, the milestone review, and the release.

**Exit:** comparison report, web page, system card, milestone review, and a release.

### After milestone 1: framework comparison

Rebuild the milestone 1 agent on LangGraph and on Pydantic AI, time-boxed, and compare both with our own loop on the same eval set: results, code size, typing, tracing, and what each takes control of. Written up as a learning note.

### After milestone 1: model routing

A time-boxed learning project: send each question to a small or a large model, and compare that with always using one. The product keeps one model per profile unless [routing earns its place](#later-only-on-evidence). Written up as a learning note.

### After milestone 1: fine-tune the answer checker

Optional and time-boxed. A small model reads the passages and the answer, and says whether they support it. Three ready-made ones [failed the first test](../research/research-log.md#2026-12-28-can-a-small-model-spot-the-wrong-answers), one of them narrowly. Before trying again:
- measure an answer, a check, and the next answer in a row, because both models may not fit in memory together;
- score what it adds to the quote check, on new questions, with the line for a warning fixed beforehand;
- have at least 6 wrong answers. If it really catches three in four, that is enough to show it beats the quote check, which caught one in four. Showing that it beats a coin flip takes about 23.

Then fine-tune it on the owner's marked answers, keep some aside, and see whether it beats the ready-made one. Written up as a learning note.

### After milestone 1: eval frameworks

Port about five cases to Inspect AI and promptfoo, and compare them in a learning note.

## Milestone 2: persisted runs, API, and observability

**Delivers:** runs persisted in PostgreSQL and served through a versioned API with streamed events; the tracing backend; evals gating CI.

### M2.1: PostgreSQL persistence

PostgreSQL 18 in Docker Compose, through psycopg 3, with the search chosen in M1.6 moved onto it. Schema, migrations, repositories, transaction boundaries, run, step, and event persistence, idempotency records, document index tables, and the `audit_events` table with insert-and-select-only grants, migrated from the M1 JSONL with the chain intact. `run_events` gets the same insert-and-select-only grants, and content cleanup gets its PostgreSQL 18 race test ([data model](../design/data-model.md#postgresql-implementation-m21)). Review the API and data-model specs first. Then the durability experiment from [ADR 0018](../adr/0018-durable-execution-decided-in-m2.md): our own step log, DBOS, and Temporal, each killed mid model call, mid tool call, and during an approval wait. A backup of the database and the HMAC key file, with a restore that is tested.
**Decide:** keep psycopg 3 or switch to asyncpg, by the workload benchmark in the [PostgreSQL note](../research/postgres-18-vs-19.md#workload-benchmark) (the version is already 18).
**Exit:** tests cover conflicts, restart recovery, uniqueness, and concurrent access; the durability mechanism is chosen and recorded in an ADR, with the experiment's results.

### M2.2: API and event streaming

Versioned REST API, SSE events, idempotency keys, error envelope, scheduled and event-triggered runs through the same create-run path, and a feedback endpoint. The CLI becomes an API client. Follow-up questions, rewritten to stand alone before search. The application image that [ADR 0012](../adr/0012-portable-deployment.md) requires, with the health endpoints, started once from a fresh clone on a clean Linux host.
**Exit:** a client can run a task and reconstruct its progress from events alone.

### M2.3: Trace viewer and CI eval gate

Langfuse and Phoenix, each as an optional Compose profile, compared on the same traces and chosen by the criteria in the [observability spec](../design/observability.md#trace-viewer-m23); the choice goes in an ADR. Metrics exported over OTLP to Prometheus 3 in Compose, its receiver reachable only on the Compose network. The public eval set runs in CI and fails the PR when a paired comparison with the milestone 1 baseline (exact McNemar test on the whole set) shows a significant regression. If any case from the regression set fails again, a person must look at it before the PR merges, whatever the test says ([ADR 0017](../adr/0017-eval-first.md#amendment-2026-12-26)).
**Exit:** a bad run can be diagnosed from its trace and records alone; a deliberate quality regression fails CI.

## Milestone 3: multiple users

**Delivers:** local accounts, authentication, per-user folder permissions, approvals, a web run inspector.

### M3.1: Identity and authorisation

Local accounts with Argon2id passwords, scoped API tokens, sessions with CSRF protection, per-user folder grants, admin role ([security spec](../design/security.md#identity-m31)). File permissions are enforced by the application's authorisation layer, because the agent runs as one OS user, and row-level security backs it in PostgreSQL.
**Exit:** tests show one user's runs, files, and results are invisible to another, including with an application check deliberately removed (RLS still holds).

### M3.2: Approvals and web inspector

Approval requests bound to exact actions, with expiry. The web page from M1.9 grows to browse runs and approve or deny, under the same rules for untrusted text.
**Exit:** approval replay, argument mutation, and expiry tests pass.

### M3.3: Serving under load

Load-test the local model server with several concurrent users: Ollama and vLLM behind the same adapter, the same model in each server's preferred format, measuring throughput, time to first token, and p95 latency.
**Exit:** the serving choice for multi-user use, recorded with its numbers.

## Milestone 4: write actions and MCP

**Delivers:** the agent writes summaries and reports, plans and carries out multi-step file changes with approval and undo, and uses MCP tools.

### M4.1: Output writing

The tool registry, policy checks, and risk tiers come first, moved from M1.5. Then summaries and reports, written to a per-user output folder only, with one setting that turns write tools off without a release.
**Exit:** contract and permission tests pass; writes outside the output folder are impossible, and tests prove it.

### M4.2: Orchestrator

Plans as data, DAG validation, dependency resolution, bounded concurrency, failure policies, cancellation ([runtime spec](../design/runtime.md#orchestration)). A bulk file reorganisation is the first real plan. Then the prompt-injection pattern: plan-then-execute vs a quarantined reader, compared on injected-content cases and adaptive attacks ([security spec](../design/security.md#prompt-injection)).
**Exit:** tests prove validation, dependency order, bounded parallelism, the failure policy, and clean cancellation; the injection pattern is chosen in an ADR, and no `external`-tier tool ships before it.

### M4.3: File organisation

Rename, move, and tag, run as orchestrated plans with a preview, approval, an undo journal, and idempotent operations.
**Exit:** every change can be previewed, approved, and undone; partial failures leave a recoverable state.

### M4.4: MCP

MCP client adapter, server lifecycle, trust policy ([security spec](../design/security.md#mcp-trust-m44)). MCP tools go through the same registry, policy, and dispatcher path. First-party and remote servers only; third-party local servers wait for the M5 sandbox.
**Exit:** a test MCP server's tool runs under the same policy and audit as a native tool.

## Milestone 5: sandboxed code execution

### M5.1: Execution broker and sandbox

Structured execution requests, per-run workspaces, worker identity, resource and network limits, artifact handling, cleanup, audit.
**Decide:** the sandbox backend ([research note](../research/local-sandbox-options.md)), including KVM feasibility. It must run on a plain Linux host, not only WSL.
**Exit:** negative tests show filesystem, network, process, and resource access outside the grant is blocked. No arbitrary execution before this.

## Milestone 6: browser

**Delivers:** read-only browsing of user-approved sites through the execution broker: fetching and reading pages, following links within the grant, and citing pages like documents. The browser runs in the M5 sandbox with its own profile, never the user's signed-in browser. CAPTCHAs and other bot checks are never bypassed; the run stops and asks the user. Web content is untrusted input under the same injection defences as documents. Scoped in detail when the milestone starts, with the threat model updated first.

## Milestone 7: enterprise profile

**Delivers:** the same system in the shape a large company would run it, using free local stand-ins. Candidate tools: Keycloak (SSO), OpenSearch or PGroonga (Japanese search), vLLM behind a model gateway, kind or k3d with Terraform, Langfuse; classification and export-control policy; Japanese eval cases. Tools are chosen when the milestone starts. Scope is in the [enterprise gap note](../research/enterprise-gap.md).

## Every milestone ends with

- a release, on top of any made along the way: merging the open release-please PR produces the semantic version tag, changelog, release notes, and an SBOM ([ADR 0021](../adr/0021-supply-chain-and-releases.md));
- the release review below, scoped to that milestone;
- a learning note.

## Later, only on evidence

Each needs a measured reason before it starts.

- **Context compaction and memory:** when runs exceed the usable context in measured cases.
- **Tiered model routing:** when one model per profile measurably costs too much or fails a task category.
- **Running it for other people:** alerts with a page on what to do, limits per person, scoring a sample of live answers, and restarting on new code while a run waits. Until then the owner sees every answer and every failure.
- **Subagents:** when delegation measurably improves success on chosen evals.
- **A hierarchical model of the eval results:** when many questions share a manual, so their results aren't independent.

## Release review

Before calling any milestone production-ready for a stated scope:

- **Scope:** supported users, workload, hosts, threat model, residual risks.
- **Correctness:** state-machine and contract tests; invalid plans, tools, and paths fail closed.
- **Reliability:** bounded retries; idempotency or an explicit unknown-outcome policy per side-effecting tool; backup and restore actually exercised.
- **Security:** model output is never authorisation; deny-by-default scopes; bound approvals; redaction; no unintended network exposure.
- **Quality:** reproducible eval results with thresholds from measured baselines.
- **Operations:** runs reconstructable from records; correlated telemetry; cost within budget.

A failed high-severity security or data-integrity check is never offset by a good average eval score.
