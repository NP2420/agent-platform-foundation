# Architecture

**Status:** The principles and boundaries are accepted ([ADRs 0001–0009](../adr/README.md), [0012](../adr/0012-portable-deployment.md)). Each component is built in the milestone the [roadmap](../project/roadmap.md) gives it; until then this describes the plan.

A Python modular monolith with explicit adapter boundaries. The boxes below are logical components, not services. The application core runs in one process; splitting it needs evidence (scaling, independent deployment). Two things are outside that process by design, not by choice: the execution broker and its restricted workers, which are mandatory separate process boundaries from M5.1, and external MCP servers, which run remotely or as separate local processes and stay separate trust domains.

## Principles

1. The model proposes; deterministic code validates, authorises, schedules, and executes.
2. The runtime owns the agent loop. Clients submit commands and render events; they hold no agent or authorisation logic.
3. The orchestrator is our own code, framework-independent, and in-process to start.
4. Model providers and tool transports sit behind internal interfaces (ports and adapters).
5. Model output, MCP servers, web content, documents, and tool results are untrusted input.
6. Model-generated code and shell commands never run in the API process.
7. Application state (PostgreSQL) and telemetry (traces, logs, metrics) are separate records with different retention rules.
8. Every external side effect has defined retry and idempotency behaviour.
9. New services and infrastructure need evidence, not anticipation.

## Milestone 1 is smaller

Most of the components below come later. In milestone 1, `agent ask` runs one fixed pipeline: read the folder, search it, ask the model once, and check every quote. The model answers from what search found, and never chooses a step. This is a [C4 container diagram](https://c4model.com/diagrams/container): a container is anything that runs or stores data.

![What runs when you ask a question: the agent command reads your documents, uses a separate process for PDF and PowerPoint, asks Ollama for a draft answer, checks its quotes, and saves the run. Everything is on your laptop.](images/milestone-1.svg)

- **No separate run manager or runtime yet.** `application/` does both jobs: `recording.py` starts, limits, and records the run, and `answering.py` holds the steps.
- **The agent loop is an option in the evals only.** It can search again, in `loop.py`. It becomes the default if it meets its [rule](service-objectives.md#when-the-agent-loop-becomes-the-default).
- **No dispatcher or policy engine.** Search is the only tool, and it can only read. The first tool that writes needs both ([M4.1](../project/roadmap.md#m41-output-writing)).

## Components

**CLI.** The first client. In milestone 1 it calls the runtime directly; from milestone 2 it is an API client like any other.

**API / control plane.** Request validation, run creation and queries, approval and cancellation commands, event streaming over SSE, quotas. FastAPI. No reasoning logic, no user code. See [api.md](api.md).

**Run manager.** Creates runs, binds each to an agent configuration version, enforces lifecycle transitions, and coordinates persistence. A thread (conversation) can contain many runs.

**Agent runtime.** The bounded model ↔ tool loop: the model proposes each next step and the runtime carries it out. See [runtime.md](runtime.md).

**Document reading.** Turns the files in a chosen folder into passages that keep their file and their heading, page, or slide. PDF and PowerPoint files are read in a separate process, so a damaged one can't take the program down; that is not a sandbox. What can't be read is reported, never skipped silently.

**Search.** Finds the passages for a question, behind a port, so the way it ranks them can change without touching its callers ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md)). Later it is also a native tool, `search_files` ([tools.md](tools.md#tool-kinds)).

**Evidence check.** Deterministic code compares each quote with the passage it cites. An answer whose quotes don't hold up is marked unverified, whatever the model says.

**Context manager.** Builds each model request from stored history under a token budget: selects, summarises, retrieves, or drops messages. It is not the store of record. Compaction keeps provenance and never silently drops hard constraints.

**Model gateway.** Maps a logical profile to a provider adapter. Owns capability checks, timeouts, safe retries, and usage accounting. A retry is a new attempt with its own `attempt_id` and its own intent and outcome events in the run's log, so retries are never hidden from run history. The gateway never writes to the database: it reports each attempt through a recorder port that the application layer provides. No automatic fallback between models or providers. See [models.md](models.md).

**Orchestrator.** Validates plans (as data), schedules ready nodes under concurrency and budget limits, and handles failure and cancellation. Executes registered operations only. The runtime owns the model-driven loop; the orchestrator runs only explicitly structured multi-step plans and never asks the model what to do next. See [runtime.md](runtime.md#orchestration).

**Tool registry and dispatcher.** The registry holds trusted definitions; the dispatcher validates arguments, executes with timeouts, normalises output, and records the invocation. Native and MCP tools share this path. See [tools.md](tools.md).

**Authorisation can't be bypassed.** The runtime asks the policy engine for each proposed call, but the dispatcher enforces the result: it executes a call only when it carries an authorisation for exactly that call (an allow decision, or an approved approval), and refuses otherwise. No other path reaches a tool. Mechanics are in [tools.md](tools.md) and [security.md](security.md).

**Policy engine.** Decides allow, deny, or require-approval from identity, granted scopes, tool risk, and resource limits. A model's claim that something is safe counts for nothing.

**Execution broker.** A separate process boundary for filesystem, shell, browser, and code. Accepts structured, policy-checked requests and runs them in restricted workers. The sandbox backend is open. Before M5.1, code and shell execution don't exist, with no in-process fallback. From M5.1, execution requires a healthy, approved sandbox; otherwise it fails closed. See [security.md](security.md).

**Persistence.** PostgreSQL holds agent versions, threads, messages, runs, and each run's append-only event log. The log is the authority for a run: run state, steps, tool invocations, and approvals are views of it, and content (prompts, outputs, tool arguments and results) lives in separate content records that events refer to. Only runs are logged this way; it does not make the system event-sourced. See [ADR 0024](../adr/0024-run-history.md) and [data-model.md](data-model.md).

**Event projector.** Turns a run's internal events into the public event stream: drops internal-only types and fields, never includes content, and keeps each event's ID and sequence number for cursors. SSE serves only projected events ([ADR 0024](../adr/0024-run-history.md#public-stream)).

**Observability.** See [below](#observability).

```mermaid
flowchart TB
    Client[API / SDK clients] --> API[FastAPI control plane]
    API --> RM[Run manager]
    RM --> Runtime[Agent runtime]
    Runtime --> Context[Context manager]
    Runtime --> Router[Model gateway]
    Router --> Ollama[Ollama]
    Router --> Providers[Optional remote providers]
    Runtime --> Policy[Policy engine]
    Runtime --> Evidence[Evidence check]
    Runtime --> Dispatcher[Tool dispatcher]
    Runtime -->|multi-step plans only| Orchestrator[Orchestrator]
    Orchestrator --> Dispatcher
    Dispatcher --> Native[Native tools]
    Native --> Search[Search]
    Reading[Document reading] --> Search
    Dispatcher --> MCP[MCP client adapter]
    Dispatcher --> Broker[Execution broker]
    MCP --> MCPServers[External MCP servers]
    Broker --> Sandbox[Sandboxed worker]
    RM --> DB[(PostgreSQL)]
    Runtime --> DB
    Dispatcher --> DB
    DB --> Projector[Event projector]
    Projector --> Events[SSE event stream]
    API --> Events
```

## Trust boundaries

| Actor | Role | Trust |
|---|---|---|
| API client | Creates runs, streams events, approves, cancels | Authenticated; request content untrusted |
| Agent runtime | Builds context, calls models, interprets results | Trusted code |
| Model | Produces text, structured output, tool-call proposals | Untrusted; never an authority |
| Native tool | In-process application function | Its code is trusted only for its declared capability; its output is untrusted data (principle 5). A file it reads can contain injected instructions. |
| MCP server | External tool provider | Separate trust domain; metadata and output untrusted |
| Execution worker | Runs powerful operations | Separate boundary, least privilege |
| PostgreSQL | Application state | Trusted, access-controlled |
| Ollama | Local inference | Local service; keep it on loopback |

## One tool-assisted run

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API and run manager
    participant R as Runtime
    participant M as Model gateway
    participant P as Policy
    participant D as Dispatcher
    participant DB as Run log (in memory and local files in M1, PostgreSQL from M2)

    C->>A: POST /v1/runs (input, idempotency key)
    A->>A: validate and admit
    A->>DB: run + run.accepted
    A->>R: start run
    R->>DB: model.requested (attempt intent)
    R->>M: generate(context, tools)
    M-->>R: tool-call proposal
    R->>DB: model.completed (attempt outcome)
    R->>DB: tool.requested (proposal, before policy)
    R->>P: authorise(tool, args, scope)
    P-->>R: allow, deny, or require approval
    alt allowed
        R->>DB: tool.authorized
        R->>D: execute(call, authorisation)
        D->>D: check the authorisation matches this call
        D->>DB: tool.started (intent, before dispatch)
        D->>D: run the tool
        D->>DB: tool.completed or tool.failed (outcome)
        D-->>R: normalised result, after the outcome is stored
        R->>M: generate(context + result)
        M-->>R: final answer
        R-->>A: final answer
        A->>DB: message + run.completed (answered)
    else needs approval
        R->>DB: approval.required, run WAITING_APPROVAL
        R-->>C: approval.required (interaction ID)
        C->>A: decision for that interaction ID
        A->>DB: approval.decided, run RUNNING (compare-and-set)
        A->>R: resume with the decision
        alt approved
            R->>D: execute(call, approval), as above
        else denied by the user
            R->>M: generate(context + denial)
        end
    else denied by policy
        R->>DB: tool.denied
        R->>M: generate(context + policy denial)
    end
```

Requests enter through the API and run manager, which validates and admits them before a run exists ([lifecycle rules](runtime.md#lifecycle-rules)); in milestone 1 the CLI plays both roles in-process. Later model calls record their attempts the same way; the diagram shows it once.

- **Every proposal is recorded before policy runs,** so denied calls stay visible in run history. Proposed, authorised, and executed calls are distinct events, matching [ADR 0024](../adr/0024-run-history.md#limits).
- **Each attempt records its intent before dispatch and its outcome after,** model retries included. The runtime records model attempts (`model.requested`, then `model.completed` or `model.failed`); retries inside the gateway are reported through the recorder port. The dispatcher returns a result only after its outcome is stored. If storing the outcome fails after the tool has run, no result is returned: the attempt has an intent and no outcome, which is treated as unknown, never as not done, and settled as [ADR 0024](../adr/0024-run-history.md#appending) and the [data model](data-model.md#idempotency) describe.
- **The run manager writes lifecycle transitions:** `run.accepted`, `approval.decided`, and the final `message` + `run.completed`, which is one atomic append after the runtime returns its answer.
- **A decision is stored before the run resumes.** `approval.decided` and the move back to `RUNNING` are one atomic append. A decision and a cancellation that arrive together are both compare-and-set transitions from `WAITING_APPROVAL`, so exactly one wins and the other is returned as moot ([concurrency and conflicts](runtime.md#concurrency-and-conflicts)).
- A user's denial returns the run to `RUNNING` and goes back to the model as information. A policy denial the model can recover from does the same without a wait; only a terminal policy block ends the run, as `COMPLETED` with outcome `policy_blocked` ([run lifecycle](runtime.md#run-lifecycle)).

## Dependency rules

- `domain` imports only Pydantic and an allowlist of standard-library modules ([ADR 0016](../adr/0016-pydantic-domain-types.md)): no web framework, ORM, provider SDK, MCP SDK, or Temporal code.
- `domain` is deterministic. It never reads the clock, generates IDs, uses randomness, logs, traces, or does I/O. It receives time and IDs as inputs and returns the new state plus immutable events. An AST-based test enforces this: imports must come from the domain itself or the allowlist, and banned calls are caught through aliases. It guards against mistakes, not deliberate evasion.
- `application` defines use cases and ports; infrastructure implements the ports. It owns the injected `Clock` and `IdFactory` and passes their values into the domain. Tests use a fake clock and a deterministic ID factory.
- `runtime` reaches models through model ports and tools through the dispatcher port.
- `orchestration` is deterministic for a given plan, state, and input. Plan validation never calls a model.
- Infrastructure (API, database, providers, MCP, telemetry, execution) lives in adapters.

## Identifiers

Every kind of ID has its own type (`typing.NewType`), so Pyright rejects passing one where another is expected:

| Type | Format |
|---|---|
| `RunId`, `StepId`, `AttemptId`, `InteractionId`, `EventId`, `ContentId`, `MessageId`, `ThreadId` | UUIDv7, generated by the application with `uuid.uuid7()` (standard library since Python 3.14) |
| `PrincipalId` | A bounded string in the issuer's format; OpenID Connect subjects are opaque strings |

- **Made or parsed, never cast.** A new ID gets its type where the application makes it, from the `IdFactory`. IDs arriving from outside (CLI, API, storage) go through the parser, which rejects anything that isn't UUIDv7 for the types we generate, before any lookup.
- **A step keeps its `StepId` across retries; every attempt gets a new `AttemptId`,** generated before its dispatch intent is recorded.
- **Not an order.** CPython keeps the generator's timestamp and 42-bit counter in process-global state with no explicit synchronisation, so the application never relies on UUID order for concurrent operations. The per-run event sequence number is the authoritative order; uniqueness is enforced by constraints from M2.1.
- **Not a secret.** UUIDs are identifiers, not security tokens. **An ID is never permission:** every access is authorised against the authenticated principal.
- PostgreSQL 18's `uuidv7()` is available for IDs the database owns, never for these.

## Source layout

The target shape. Create directories as their phase starts, not all at once.

```text
pyproject.toml, uv.lock, .python-version   # M1.1
src/agent_platform/
    domain/  application/  adapters/  runtime/  orchestration/  models/
    retrieval/  tools/  security/  persistence/  api/  observability/  evals/
tests/{unit,integration,contract,evaluation,security}/
evals/        # data only: versioned cases and results; the harness is src/agent_platform/evals/
infra/compose/
scripts/      # operational scripts; Phase 0 research scripts are in scripts/research/
docs/
```

Directories are modules in one package, not separate services or distributions. `adapters/` holds small port implementations that have no larger module of their own, such as the system clock and the UUIDv7 factory.

## Deployment

Portable by design ([ADR 0012](../adr/0012-portable-deployment.md)): containers, configuration from the environment, no state in app processes, health and readiness endpoints, logs to stdout. "No state in app processes" applies from milestone 2, when PostgreSQL arrives; milestone 1 deliberately keeps the run log and views in memory and saves a local copy of each run ([ADR 0024 amendment](../adr/0024-run-history.md#amendment-2026-12-25)). The same stack runs on the laptop or any Linux host; only configuration differs.

- **Milestone 1:** the CLI calls the runtime in-process. Ollama, or an optional hosted API, is reached at a configured endpoint.
- **Milestone 2 onward:** one Python service (API and runtime), PostgreSQL, and an optional telemetry profile, started with Docker Compose. The CLI becomes an API client.
- **Milestone 5 onward, required:** the execution broker and restricted workers as separate processes, before any code or shell execution is enabled.
- **Later, if justified:** separate API and worker processes, Temporal, TypeScript MCP servers.

## Observability

Four separate records: the run event log (the truth about runs; step records are views of it), audit events (hash-chained security facts), traces (OpenTelemetry, with GenAI conventions), and structured logs and metrics. Metadata and digests by default, never raw content. An LLM trace viewer arrives in M2.3. Details, including retention, are in [observability.md](observability.md).

## Open choices

| Choice | Decided |
|---|---|
| Durable execution: our own step log, DBOS, or Temporal | M2.1, by experiment ([ADR 0018](../adr/0018-durable-execution-decided-in-m2.md)) |
| Async database driver: psycopg 3 or asyncpg | M2.1, by workload benchmark ([tech stack](tech-stack.md#persistence)) |
| ASGI server and worker topology | Not yet scheduled; needed by the API in M2.2 ([API spec](api.md)) |
| Model routing policy | Only on evidence ([roadmap](../project/roadmap.md#later-only-on-evidence)); no automatic fallback meanwhile ([models](models.md)) |
| Sandbox backend | M5.1 ([sandbox options](../research/local-sandbox-options.md)) |
| Artifact storage beyond local disk | When artifacts outgrow local disk ([data model](data-model.md#artifacts)) |

Already decided: Python 3.15 ([ADR 0014](../adr/0014-python-toolchain.md)); PostgreSQL 18, from M2.1 ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md)). The driver is psycopg 3 until the M2.1 workload benchmark, which may replace it with asyncpg for async access (the row above).
