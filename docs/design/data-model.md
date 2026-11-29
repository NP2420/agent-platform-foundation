# Data Model

**Status:** PostgreSQL 18 is accepted as the system of record, with psycopg 3. The search tables arrive in M1.6 ([ADR 0019](../adr/0019-search-architecture.md)); the rest are conceptual until M2.1.

## Principles

- PostgreSQL holds application truth. Temporal history and telemetry are not substitutes.
- A thread (conversation) and a run (one execution) are separate entities.
- Each run references an immutable agent configuration version.
- Each run's append-only event log is the authority for that run; `runs`, `run_steps`, `tool_invocations`, and `approvals` are views of it, written in the same transaction ([ADR 0024](../adr/0024-run-history.md)). Only runs are logged this way, so this is not event sourcing, and the docs shouldn't call it that.
- JSONB for bounded event payloads; typed columns for anything that is queried or constrained. Content (prompts, outputs, tool arguments and results) goes in content records, never in payloads.
- A local transaction cannot include a remote side effect. Uncertain outcomes are modelled explicitly.
- Transactions stay short and never span a model or network call.

## Entities

| Table | Purpose |
|---|---|
| `agent_definitions` | Stable logical agent identity |
| `agent_versions` | Immutable instructions, tool grants, model policy |
| `model_profiles` | Role and routing policy |
| `threads` | Conversation container |
| `messages` | User, assistant, and tool messages with content blocks |
| `runs` | One execution: current state, budgets, result reference (a view of its events) |
| `run_steps` | A model, tool, planning, or approval step (a view of its events) |
| `run_events` | The run's append-only event log, sequenced per run: the authority for the run |
| `content_records` | Content kept apart from events: classification, size, digest, key ID, and bytes that retention can delete |
| `tool_definitions` | Versioned tool registrations |
| `tool_invocations` | Intent, attempt, result, and outcome state (a view of run events) |
| `approvals` | A request and decision tied to one exact action (a view of run events) |
| `artifacts` | Metadata for files produced by runs (bytes stored elsewhere) |
| `audit_events` | Hash-chained security facts; the application role can only insert and select ([observability spec](observability.md#audit-trail)) |
| `users`, `folder_grants` | Accounts (Argon2id password hash with its parameters) and per-user approved folders (milestone 3; a single local principal before that) |
| `api_tokens`, `sessions` | Hashed scoped tokens with expiry and revocation; server-side sessions (milestone 3, [security spec](security.md#identity-m31)) |
| `documents` | Indexed file: owner, path, size, modification time, content hash, document version, applicability (equipment model, revision, date; or product version), source and licence for corpus files, `language` (detected, BCP 47), `classification` (`public`, `internal`, `restricted`) ([ADR 0020](../adr/0020-data-and-model-governance.md)) |
| `passages` | Searchable chunk of a document: section path, page, line range, token count, an optional context note with the model and prompt version that wrote it (contextual retrieval, [ADR 0019](../adr/0019-search-architecture.md)), a BM25 index (pg_textsearch), and one vector column per registered embedding model (pgvector, HNSW) |

Every record that belongs to someone carries the owning principal from the start, so adding accounts in milestone 3 needs no migration of meaning. From M3.1, row-level security on every owned table enforces it in the database as well as in code. No organisation or tenant tables beyond that.

Evaluation cases and results stay as versioned files in `evals/`, not database tables, until there is a reason to query them.

```mermaid
erDiagram
    AGENT_DEFINITION ||--o{ AGENT_VERSION : versions
    AGENT_VERSION ||--o{ RUN : configures
    THREAD ||--o{ MESSAGE : contains
    THREAD ||--o{ RUN : contains
    RUN ||--o{ RUN_STEP : has
    RUN ||--o{ RUN_EVENT : records
    RUN ||--o{ CONTENT_RECORD : stores
    RUN_EVENT }o--o{ CONTENT_RECORD : references
    RUN_STEP ||--o{ TOOL_INVOCATION : requests
    TOOL_DEFINITION ||--o{ TOOL_INVOCATION : defines
    RUN ||--o{ APPROVAL : pauses_for
    TOOL_INVOCATION ||--o{ APPROVAL : may_require
    RUN ||--o{ ARTIFACT : produces
    USER ||--o{ FOLDER_GRANT : approves
    USER ||--o{ DOCUMENT : owns
    DOCUMENT ||--o{ PASSAGE : splits_into
```

## Runs and events

The design is in [ADR 0024](../adr/0024-run-history.md). In short:

- `run_events` is keyed by `(run_id, seq)`, with `event_id` unique. `seq` has no gaps, and the last `seq` is the run's version for compare-and-set.
- Each transition is one atomic append of one or more events. `runs` and the other views are updated in the same transaction.
- Inserting an existing `event_id` with the same content is acknowledged and not stored again.
- After a terminal state, only late outcomes for attempts with a recorded intent are accepted.
- Payloads are versioned, upcast when read, bounded at 16 KiB per event, and hold references to content records rather than content. Each run's event count is capped by a limit derived from its budgets.
- Content records carry a SHA-256 digest (`public`) or a keyed HMAC-SHA-256 digest with its `key_id` (`internal`, `restricted`), verified on every read.

In M1 the log, views, and content records are in memory, behind the same ports M2.1 implements on PostgreSQL.

## Idempotency

- A client `Idempotency-Key` applies to run creation, scoped to principal and endpoint ([API](api.md#idempotency-and-races)).
- Tool invocation idempotency is a separate mechanism.
- Claims and records are protected by unique constraints and transactions.
- Persist intent before an external operation; reconcile afterwards.
- A crash between remote success and the local write leaves an ambiguous outcome. Resolve it with the remote side's idempotency key or a status check; otherwise record `unknown` and apply a defined recovery policy.
- No claim of exactly-once effects across arbitrary systems.

## Async access

SQLAlchemy's `AsyncSession` is stateful and must not be shared between concurrent tasks. Use one session per unit of work. Never pass a live session through long-running agent context or hold a transaction open while waiting on a model or the network.

## Artifacts

PostgreSQL stores the metadata: owner, run, path or object key, media type, size, checksum, retention, classification. The bytes go on local disk, or an object store later. Paths resolve through an artifact service; model or tool output never chooses a host path. Quotas, path normalisation, cleanup, and access control all apply.

## Retention

Retention is defined separately for messages, raw model and tool payloads, audit events, traces, and artifacts; the defaults are in the [observability spec](observability.md#retention). Deletion and redaction keep required audit facts without keeping sensitive content. Raw prompts and tool output are not stored by default when metadata or digests are enough. Deleting content removes a content record's bytes and keeps only its ID, run, classification, digest, key ID, and a deletion marker, so run history stays intact. The bytes follow the retention of the message or run that owns them and are kept until the last retained reference expires ([ADR 0024](../adr/0024-run-history.md#content-records)).
