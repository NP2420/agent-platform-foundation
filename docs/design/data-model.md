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

- Each run's events are numbered by `seq`, with no gaps; the last `seq` is the run's version for compare-and-set.
- Each transition is one atomic append of one or more events. `runs` and the other views are updated in the same transaction.
- An append is all or nothing, compared by `event_id` with what is already stored:
  - no `event_id` exists yet: the whole batch is appended;
  - every `event_id` exists with identical content: the original append is acknowledged and nothing is duplicated;
  - a partial overlap, or any existing `event_id` with different content: the whole batch is rejected with a conflict, and nothing is committed.
- After a terminal state, only late outcomes for attempts with a recorded intent are accepted.
- Payloads are versioned, upcast when read, bounded at 16 KiB per event, and hold references to content records rather than content. Each run's event count is capped by a limit derived from its budgets.

In M1 the log, views, and content records are in memory, behind the same ports M2.1 implements on PostgreSQL.

### Content records

- **Digests.** SHA-256 for `public` content; a keyed HMAC-SHA-256 with its `key_id` for `internal` and `restricted` content.
- **Integrity on every read.** All six fields of the event's content reference (`content_id`, `size`, `classification`, `digest_alg`, `digest`, `key_id`) must match the stored record, and the digest is recomputed from the bytes. Any mismatch fails closed: the content isn't returned.
- **Expiry.** The bytes follow the retention of the message or run that owns them, and are kept until the last retained record that references them expires. Debug-capture content is the exception: it expires 7 days after each record is created, whatever references it. Every record stores its retention class when created, a debug-capture record also its fixed expiry, and a debug copy is always a separate record.
- **Explicit deletion,** such as an erasure request, removes the bytes at once, even while other records still reference them.
- **What a deleted record keeps.** After its bytes are removed, for either reason, a record keeps only `content_id`, `run_id`, `classification`, `digest_alg`, `digest`, `key_id`, and a deletion marker with its time and reason (`expired` or `deleted`). The bytes, media type, size, retention class, and any debug-capture expiry are removed. A read reports the content as deleted, and the events that reference it are unchanged.
- **Orphans.** Content is written before the event that references it, so a crash or a rejected append can leave a record nothing refers to. Cleanup removes only records that no event references after a grace period (provisional default 24 hours) and that aren't being written or attached to an event. Cleanup must never delete content while an append that references it is in progress; the mechanism is below.

### PostgreSQL implementation (M2.1)

- **`run_events`** has primary key `(run_id, seq)` and a unique `event_id`.
- **Append-only.** The application's database role has `INSERT` and `SELECT` on `run_events` and nothing else, so no code path can update or delete a historical event. Deleting a whole run under retention runs under a separate role, as for [audit events](observability.md#audit-trail).
- **Content references.** Each event's content references are rows in `run_event_content (run_id, seq, content_id)`, inserted in the append's transaction alongside the payload, with a foreign key to `content_records` that restricts deletion. A deleted record keeps its row, so references to it stay valid.
- **Orphan cleanup** deletes a `content_records` row only if it is older than the grace period and has no reference row. The foreign key closes the race: inserting a reference locks the content row against deletion until the append commits, and an append whose content row has already been deleted fails the key check and is rolled back. Either way no event references missing content.
- **Cleanup batches.** Cleanup runs in small batches, one transaction each. It first locks candidate rows with `SELECT … FOR UPDATE SKIP LOCKED`, which skips any row an in-progress append is referencing instead of waiting on it, then deletes the locked rows with the no-reference condition checked again. While cleanup holds a row's lock, no new reference to it can commit. If the foreign key still rejects a delete, that batch's transaction rolls back whole, nothing is lost, and its rows are retried on the next pass; other batches carry on. Skipped rows are retried the same way.
- **Where the bytes live.** In M2.1 content bytes are stored in the `content_records` row, so deleting the row or clearing its bytes is one transaction and there is no crash window. Each record has an explicit, configurable maximum size (provisional default 10 MiB), and a larger write is rejected. The limit is enforced while content is received or streamed, before a whole record is buffered in memory, and it doesn't replace per-run and per-user storage quotas. PostgreSQL's 1 GB value limit is never the bound. Artifacts stay separate from content records ([artifacts](#artifacts)). Moving content to external object storage is revisited if evidence on size, backup and restore, write amplification, or retention calls for it. If bytes ever move outside PostgreSQL, a crash between the database change and the external delete would leave bytes behind. Then the transaction that deletes the row or clears its bytes also inserts an outbox row naming the external object; a worker deletes the object, treating "already gone" as success, and removes the outbox row only afterwards, so the delete is retried until it happens.
- **In M1** the in-memory store gets the same guarantee from the per-run lock: an append and the cleanup of that run's content take the same lock.
- An integration test against PostgreSQL 18 runs the race in both orders and checks that no committed event references missing content. A PostgreSQL 16 run of the same locking already behaves this way ([research log](../research/research-log.md#2026-11-28-run-history-production-practice-and-limits)).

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

Retention is defined separately for messages, raw model and tool payloads, audit events, traces, and artifacts; the defaults are in the [observability spec](observability.md#retention). Deletion and redaction keep required audit facts without keeping sensitive content. Raw prompts and tool output are not stored by default when metadata or digests are enough. Content records keep run history intact when their bytes go: expiry and explicit deletion are described under [content records](#content-records).
