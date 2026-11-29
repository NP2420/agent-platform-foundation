# ADR 0024: Run History as an Append-Only Event Log per Run

- **Status:** Accepted
- **Date:** 2026-11-28
- **Refines:** [ADR 0018](0018-durable-execution-decided-in-m2.md) (step records become views of the event log)

## Context

The [run lifecycle](../design/runtime.md#run-lifecycle) needs a record of what happened that still makes sense when a run is cancelled mid-tool, a wait expires, or a result arrives after the run has ended. The same record serves three readers: clients replaying a run over SSE, an auditor asking what the system did, and the M2.1 recovery work, which resumes a run from its last recorded step.

Current-state tables alone can't do this: they keep where a run ended up, not how it got there, and they have nowhere to put a late result. Full event sourcing, where every entity is rebuilt from events, is more than this needs.

Production practice ([research log](../research/research-log.md#2026-11-28-run-history-production-practice-and-limits)):

- PostgreSQL event stores such as Marten keep one stream per entity with a per-stream version number and a unique constraint on stream and version. That is the shape of our `run_id` and `seq`, with the compare-and-set from the run lifecycle.
- Temporal caps a workflow's history at 51,200 events or 50 MB and warns at 10,240 events or 10 MB. Unbounded histories are a known failure mode.
- Old event versions are upcast when read, never rewritten.
- Sensitive payloads go in a separate store and events hold a reference (the "forgettable payloads" pattern), so content can be deleted while the history stays intact.

## Decision

### The log is the authority for a run

Each run has one append-only event log. The run's current state, its step records, its tool invocations and approvals, and the public event stream are all views computed from that log. In M1 the log and views live in memory; from M2.1 the views are written in the same transaction as the events they come from, so they can't disagree.

Only runs are logged this way. Threads, messages, agent versions, documents, and everything else are ordinary tables, and the `runs` table is read directly, not rebuilt from events on every load. Run history is event-logged; the system is not event-sourced, and the docs don't call it that.

### Appending

- **Sequence.** `seq` starts at 1 and has no gaps within a run. The run's version is its last `seq`, which is what the [compare-and-set](../design/runtime.md#concurrency-and-conflicts) checks.
- **One transition, one append.** Every lifecycle transition is a single atomic append of one or more events, under the per-run lock in M1 and in one transaction from M2.1. Each event type has a fixed effect on the state (none, or a target state), held as data, so replaying the log reproduces the state exactly.
- **Interactions open and close with their own events,** in the same append as the transition they cause:

  | Transition | Append |
  |---|---|
  | `RUNNING` to `WAITING_APPROVAL` | `approval.required` |
  | Approved or denied, back to `RUNNING` | `approval.decided` |
  | Approval expired | `approval.expired`, `run.failed` |
  | `RUNNING` to `WAITING_INPUT` | `question.asked` |
  | Answered, back to `RUNNING` | `question.answered` |
  | Question expired, back to `RUNNING` | `question.expired` |
  | Cancelled while waiting | `approval.withdrawn` or `question.withdrawn`, `run.cancelled` |

  Replaying an append that closes an interaction clears the pending `interaction_id`.
- **Intent before outcome.** An attempt's intent (`model.requested`, `tool.started`) is appended before the call is dispatched, and each attempt has at most one outcome event. Whenever a run ends, for any reason, every attempt still unsettled gets an `attempt.outcome_unknown` marker in the terminal append. Its late outcome can still be appended afterwards.
- **Idempotent.** Appending an `event_id` that already exists with identical content is acknowledged and not stored again; the same `event_id` with different content is an error.
- **After a terminal state,** the only accepted append is a late outcome for an attempt that has an intent and no outcome. It is marked late and never changes the lifecycle.
- **Not in the log:** rejected interaction responses, which go to the audit trail ([runtime](../design/runtime.md#concurrency-and-conflicts)), and streaming token deltas (see the public stream below).

### Envelope

| Field | Meaning |
|---|---|
| `event_id` | UUIDv7; identity and de-duplication |
| `run_id` | The run's log this event belongs to |
| `seq` | Order within the run; authoritative |
| `type` | A stable dotted name from a closed enum |
| `schema_version` | The payload version for this type, from 1 |
| `recorded_at` | UTC time of the append |
| `trace_id` | The active trace at append time, if any; diagnostic only, never used in logic |
| `correlation_id` | The request or command that led to the event |
| `actor` | The principal, or a named system component from a closed set |
| `payload` | Typed per event type and bounded |

There is no generic `causation_id`. An event that follows from another carries a typed reference in its payload: `attempt_id` links an outcome to its intent, `interaction_id` links an answer or decision to its question or approval, and `step_id` groups the attempts of one step. Payloads hold IDs, sizes, counts, timings, outcomes, and content references, never content.

### Content records

Prompts, model outputs, tool arguments and results, questions, answers, and file excerpts are stored as content records, apart from events. An event refers to one by a content reference: `content_id`, `classification`, `size`, `digest_alg`, `digest`, and `key_id`.

**Digests:**

- **`public` content:** plain SHA-256 of the bytes, so anyone can check it against the source file.
- **`internal` and `restricted` content:** HMAC-SHA-256 with a server-held key. Binding the content ID and classification means a digest can't be moved to another record, and a record can't be relabelled without detection. A plain hash would let anyone confirm a guessed short input ("yes") from its digest.

The HMAC input has one canonical encoding, so the same content always produces the same bytes to sign:

```text
"apf-content-v1"                       domain label, ASCII
u32 length + content ID                lowercase hyphenated UUID text, UTF-8
u32 length + classification            the enum value, UTF-8
u64 length + content bytes             exactly as stored
```

Lengths are unsigned big-endian integers, so no two different inputs encode to the same bytes.

**Key lifecycle:**

- Keys are server-held secrets. They never appear in clients, events, logs, traces, or API responses.
- Each digest is stored with the `key_id` that made it.
- Rotation introduces a new active key. New digests use the active key; retired keys become verification-only.
- A retired key is kept for as long as any record digested under it still has its bytes. Records kept indefinitely keep their key indefinitely, unless they are explicitly re-digested under a new key, which is an audited operation. A record whose bytes are deleted no longer needs its key, because there is nothing left to verify.
- **M1 key file.** The key is generated only on first start, when the data directory holds no data yet, and stored in a file in the service data directory with owner-only permissions. Creation is atomic: the key is written and flushed to a temporary file, then linked into place in a way that fails if a key file already exists, so two starting processes can't each create one.
- **Never regenerated silently.** If data exists and the key file is missing, unreadable, or has looser permissions, the service refuses to start and says why. A new key would make every existing `internal` and `restricted` digest unverifiable.
- The key can later move to a dedicated secrets store without changing any digest, because a digest depends on the key, not on where it's kept.

**Backup and recovery.** The key file is backed up with the data it protects, in the same backup set, and never committed or copied into logs. To recover: restore the data and the key file from the same backup, then start the service. Each key's `key_id` is stored with a check value, the HMAC of a fixed label under that key, and at start the service refuses to run if the key file doesn't match its check value, so a wrong or mismatched restore is caught before any read. If the key is lost, its records can't be verified and their reads fail closed. The only fixes are restoring the key or explicitly re-digesting the records under a new key, which is audited and records that the content's integrity before re-digesting was unverified. Nothing is re-keyed automatically.

**On every read** the digest is recomputed and compared in constant time (`hmac.compare_digest`), and the record's classification, algorithm, and `key_id` must match the event's reference, so a record relabelled downward fails. A mismatch or a missing key fails closed: the content isn't returned, the read raises an integrity error, and the failure is an audit event (from M1.5; logged until then). This detects corruption and tampering by anyone without the key. Like the audit trail, it doesn't protect against an administrator who holds both the database and the key.

**Orphans.** A content record is written before the event that references it. A record that no event references after a grace period (provisional default 24 hours) is an orphan, and a cleanup job deletes it completely, since no history refers to it.

**Retention.** A content record's bytes inherit the retention of the record that owns them, the message or run, which starts at 90 days. Content can be referenced more than once (a tool result in a run and in a message, for example), so the bytes are kept until the last retained record that references them expires.

**Payload deletion versus metadata retention.** Deleting content removes the bytes. The record keeps only what history needs: `content_id`, `run_id`, `classification`, `digest_alg`, `digest`, `key_id`, and a deletion marker with the time and whether it expired or was deleted on request. Everything else, such as media type and size, is removed. A read then reports the content as deleted, not missing, and the events stay untouched. Explicit deletion, such as an erasure request, is separate from expiry: it removes the bytes at once, even while other records still reference them, and is audited.

### Versioning

- Any change to a payload's shape bumps that type's `schema_version`.
- Old versions are upcast when read, through a chain of pure functions (v1 to v2 to v3). Stored events are never rewritten. Upcasting changes one event at a time: it can't split, merge, or reorder events, which would need a new event type instead.
- Every version of every type that has ever been written has a golden fixture in the tests. CI checks that each fixture loads and upcasts to the current model. Fixtures are never edited after merge.
- An event with a version newer than the running code fails closed rather than being misread, so a rolled-back deployment can't silently misread newer history. Replaying a log that contains one stops with an error: the run isn't served or changed, and no later event is skipped. Rollback tests feed each event type a synthetic fixture one version ahead and check that it is refused, and check that the previous release's code reads everything the current release writes for types whose version hasn't changed.

### Limits

Every run's log has a hard cap on events, derived from the run's budgets instead of a fixed number, so a run that stays within its budgets can never fill its log. The cap catches bugs, such as a loop that emits events without spending any budget.

**Event cap.** With `M` model calls, `T` tool calls, `R` maximum attempts per call, `Q` questions, `B` budget dimensions, and tool concurrency `C`:

| Source | Events |
|---|---|
| Start: `run.accepted`, `run.started` | 2 |
| Model calls: per attempt, intent and outcome | `2RM` |
| Tool calls: proposed, authorised or denied, an approval opened and closed, and per attempt, intent and outcome | `T(4 + 2R)` |
| Questions: asked, and one closing event | `2Q` |
| Budget warnings, at most one per budget | `B` |
| **Reserve:** cancel request, closing the pending interaction, terminal event, and for each attempt that can be in flight, two of: its outcome, an unknown marker, a late outcome | `3 + 2(C + 1)` |

**Tool calls are charged when proposed,** before policy evaluation, including calls that policy or the user then denies. Otherwise a model that keeps proposing denied calls would fill the log without running out of budget. Proposed, authorised, and executed calls are counted separately, and only proposals are limited by the tool-call budget.

**The reserve belongs to the ending.** Every event the ending path must write is in it: the cancel request, the pending interaction's closing event (at most one, since only one interaction is pending at a time), the outcome or unknown marker of each in-flight attempt, the terminal event, and late outcomes. The store enforces it on append, not the caller:

- Ordinary events may use every slot except the reserve. An ordinary append that would cross into the reserve is rejected, and from then on only ending-path events are accepted.
- The run then ends `FAILED` with error code `event_log_full`, using the reserve, which always holds enough to close the interaction, settle or mark every attempt, end the run, and record late outcomes.

The constants live in code next to the event types. A test drives a fake run through every event-producing path (retries, approvals, questions, expiry, cancellation with a settle timeout, late outcomes) at the budget maximums and asserts that the log stays within the cap and the reserve suffices.

Illustration only, since budgets aren't set until the M1.7 baseline: `M` 50, `T` 100, `R` 3, `Q` 4, `B` 10, `C` 4 gives 1,320 ordinary events plus a reserve of 13.

**Size.** Each serialised event, envelope included, is at most 16 KiB; content goes in content records. Every payload field is bounded ([ADR 0016](0016-pydantic-domain-types.md#amendment-2026-11-28)), and a test builds each event type with every field at its maximum, filled with the characters that serialise largest, and asserts it fits. Measured with provisional bounds, the largest case is a tool failure with a 1,024-character error message, at 9,077 bytes (55% of the cap). The total size is bounded by the event cap times 16 KiB: 20.8 MiB in the illustration, against Temporal's 50 MB. Typical events are far smaller.

**Warning** at 80% of either cap, like a budget warning.

### Public stream

A projector turns the log into the public event stream. It is a pure function. Each internal event becomes zero or one public event: internal-only types and fields are dropped, content references keep their IDs and digests but never bytes, and `trace_id` and `actor` aren't published. A public event keeps its internal `event_id` and `seq`, so `seq` in the public stream may have gaps. A gap means internal-only events were dropped, not that an event was lost; clients detect loss only through the cursor errors in the API. The public schema is the [API's](../design/api.md#event-envelope) and is versioned separately from internal payloads.

- **Cursors** are opaque strings that encode the run ID and `seq`, with a format version. They aren't signed: a cursor is never permission, and every stream request is authorised against the run independently.
- **Token deltas**, if streaming is added, go to live clients only. They carry no SSE `id`, so they never move a client's cursor and are never replayed; a reconnecting client receives the completed `model.completed` event instead.
- **CloudEvents** was considered for the public envelope. It pays off when other systems consume our events; for SSE to our own clients it only renames fields. It is reconsidered when the first external event consumer appears.

## Consequences

- Every question about a run ("why did it end?", "did that tool run?", "what happened after the timeout?") is answered from one ordered record.
- Views must be kept in step with the log: in the same transaction from M2.1, with a property test in M1 that state from replay equals state from live transitions.
- Content can be deleted under retention without breaking history or digests.
- Every new event type needs its count in the limit calculation, a fixture, and a size test. That cost is deliberate.
- HMAC keys must be kept for as long as records digested under them still have their bytes, so the key file is part of backup and restore.

## Revisit when

A real run hits the event cap without a bug behind it; a second entity needs its own history (a sign to look at event sourcing more broadly); the first external event consumer appears (CloudEvents); or M2.1's durability experiment picks an engine whose own history makes this log redundant.
