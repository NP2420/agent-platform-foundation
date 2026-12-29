# ADR 0024: Run History as an Append-Only Event Log per Run

- **Status:** Accepted
- **Date:** 2026-11-28
- **Refines:** [ADR 0018](0018-durable-execution-decided-in-m2.md) (step records become views of the event log)

## Context

The [run lifecycle](../design/runtime.md#run-lifecycle) needs a record of what happened that still makes sense when a run is cancelled mid-tool, a wait expires, or a result arrives after the run has ended. The same record serves three readers: clients replaying a run over SSE, an auditor asking what the system did, and the M2.1 recovery work, which resumes a run from its last recorded step.

Current-state tables alone can't do this: they keep where a run ended up, not how it got there, and they have nowhere to put a late result. Full event sourcing, where every entity is rebuilt from events, is more than this needs.

Production practice ([research log](../research/research-log.md#2026-11-28-run-history-production-practice-and-limits)):

- PostgreSQL event stores such as Marten keep one stream per entity with a per-stream version number and a unique constraint on stream and version. Our `run_id` and `seq` are that stream and version, checked by the compare-and-set from the run lifecycle. Marten also keeps a global sequence across all streams; we don't need one, because nothing orders events across runs.
- Temporal caps a workflow's history at 51,200 events or 50 MB and warns at 10,240 events or 10 MB. Unbounded histories are a known failure mode.
- Old event versions are upcast when read, never rewritten.
- Sensitive payloads go in a separate store and events hold a reference (the "forgettable payloads" pattern), so content can be deleted while the history stays intact.

## Decision

### The log is the authority for a run

Each run has one append-only event log. The run's current state, its step records, its tool invocations and approvals, and the public event stream are all views computed from that log. In M1 the log and views live in memory, with a local copy of each run ([amendment](#amendment-2026-12-25)); from M2.1 the views are written in the same transaction as the events they come from, so they can't disagree.

Only runs are logged this way. Threads, messages, agent versions, documents, and everything else are ordinary tables, and the `runs` table is read directly, not rebuilt from events on every load. Run history is event-logged; the system is not event-sourced, and the docs don't call it that.

### Appending

- **Sequence.** `seq` starts at 1 and has no gaps within a run. The run's version is its last `seq`, which is what the [compare-and-set](../design/runtime.md#concurrency-and-conflicts) checks.
- **One transition, one append.** Every lifecycle transition is a single atomic append of one or more events. In M1 an append is one synchronous call with no `await` inside, behind the per-run lock; from M2.1 it is one transaction. Each event type has a fixed effect on the state (none, or a target state), held as data, so replaying the log reproduces the state exactly.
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
- **Idempotent, per batch.** An append is compared with what is already stored by `event_id`:
  - every `event_id` is new: the batch is appended;
  - every `event_id` already exists with identical content, in the same order: the retry is acknowledged and nothing is stored again;
  - anything else, including a mix of stored and new `event_id`s, or a stored `event_id` with different content: the whole batch is rejected with a conflict, and none of it is appended.
- **After a terminal state,** the only accepted append is a late outcome for an attempt that has an intent and no outcome. It is marked late and never changes the lifecycle.
- **Not in the log:** rejected interaction responses, which go to the audit trail ([runtime](../design/runtime.md#concurrency-and-conflicts)), and streaming token deltas (see the public stream below).

### Event types

This is the authoritative list. A type is internal unless it is explicitly marked public, so a new type or field never reaches the API by default. The API's public event list is exactly the types marked public here.

| Type | Replay effect | Public |
|---|---|---|
| `run.accepted` | Creates the run, `QUEUED` | Yes |
| `run.started` | `QUEUED` to `RUNNING` | Yes |
| `run.cancel_requested` | `RUNNING` to `CANCELLING` | Yes |
| `run.completed`, `run.failed`, `run.cancelled` | To the terminal variant, with its outcome, failure, or `requested_by` | Yes |
| `model.requested` | None: a model attempt's intent | Yes |
| `model.completed`, `model.failed` | None: that attempt's outcome, marked late if after a terminal state | Yes |
| `tool.requested` | None: a proposed call, charged to the budget | Yes |
| `tool.authorized`, `tool.denied` | None: the policy decision. `tool.authorized` is recorded only when policy allows a call outright; for a call that needs approval, an approved `approval.decided` is the authorisation | Yes |
| `tool.started` | None: a tool attempt's intent | Yes |
| `tool.completed`, `tool.failed` | None: that attempt's outcome, marked late if after a terminal state | Yes |
| `attempt.outcome_unknown` | None: an attempt left unsettled when the run ended | Yes |
| `approval.required` | `RUNNING` to `WAITING_APPROVAL`; opens the interaction | Yes |
| `approval.decided` | Back to `RUNNING`; closes the interaction | Yes |
| `approval.expired`, `approval.withdrawn` | Closes the interaction, in the same append as `run.failed` or `run.cancelled` | Yes |
| `question.asked` | `RUNNING` to `WAITING_INPUT`; opens the interaction | Yes |
| `question.answered` | Back to `RUNNING`; closes the interaction | Yes |
| `question.expired` | Closes the interaction; back to `RUNNING`, or in the same append as `run.failed` if the deadline has also passed | Yes |
| `question.withdrawn` | Closes the interaction, in the same append as `run.cancelled` | Yes |
| `budget.warning` | None: a budget passed 80% | Yes |

Every type listed today is marked public. New types are added here first, internal by default, with their replay effect, public projection, limit count, fixture, and size test (see Consequences). Plan events arrive with plans in M4.2.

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

**On every read** the stored record is checked against the event's content reference: `content_id`, `size`, `classification`, `digest_alg`, `digest`, and `key_id` must all match, and the digest is recomputed from the bytes and compared in constant time (`hmac.compare_digest`). Any mismatch, or a missing key, fails closed: the content isn't returned, the read raises an integrity error, and the failure is an audit event (from M1.5; logged until then). This detects corruption, a record relabelled downward, and tampering by anyone without the key. Like the audit trail, it doesn't protect against an administrator who holds both the database and the key.

**Orphans.** A content record is written before the event that references it, and that append claims it in the same atomic step. Cleanup deletes only records that are still unclaimed after a grace period (provisional default 24 hours), and claiming and deleting exclude each other, so an append can never reference content that cleanup has removed ([data model](../design/data-model.md#postgresql-implementation-m21)). An orphan is deleted completely, since no history refers to it.

**Retention.** A content record's bytes inherit the retention of the record that owns them, the message or run, which starts at 90 days. Content can be referenced more than once (a tool result in a run and in a message, for example), so the bytes are kept until the last retained record that references them expires. **Exception:** debug-capture content expires 7 days after each record is created, whatever the run's retention or any reference to it ([observability](../design/observability.md#what-is-recorded)). A debug-capture record's retention class and fixed expiry are persisted when it is created, so the retention job never infers them from other records, and a debug copy is always its own record, never shared with ordinary content that has a longer retention.

**Payload deletion versus metadata retention.** Deleting content removes the bytes. The record keeps only what history needs: `content_id`, `run_id`, `classification`, `digest_alg`, `digest`, `key_id`, and a deletion marker with the time and whether it expired or was deleted on request. Everything else, such as media type, size, retention class, and a debug-capture expiry, is removed. A read then reports the content as deleted, not missing, and the events stay untouched. Explicit deletion, such as an erasure request, is separate from expiry: it removes the bytes at once, even while other records still reference them, and is audited.

### Versioning

- Any change to a payload's shape bumps that type's `schema_version`.
- Old versions are upcast when read, through a chain of pure functions (v1 to v2 to v3). Stored events are never rewritten. Upcasting changes one event at a time: it can't split, merge, or reorder events, which would need a new event type instead.
- Every version of every type that has ever been written has a golden fixture in the tests. CI checks that each fixture loads and upcasts to the current model. Fixtures are never edited after merge.
- An event with a version newer than the running code fails closed rather than being misread, so a rolled-back deployment can't silently misread newer history. Replaying a log that contains one stops with an error: the run isn't served or changed, and no later event is skipped. Rollback tests feed each event type a synthetic fixture one version ahead and check that it is refused, and check that the previous release's code reads everything the current release writes for types whose version hasn't changed.

### Limits

Every run's log has a hard cap on events, derived from the run's budgets instead of a fixed number, so a run that stays within its budgets can never fill its log. The cap catches bugs, such as a loop that emits events without spending any budget.

**Event cap.** With `M` model calls, `T` tool calls, `R` the maximum total attempts per call (the first attempt plus its retries, so no retries means `R` is 1), `Q` questions, `B` budget dimensions, and tool concurrency `C`:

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
- The rejection and the move to `FAILED` with error code `event_log_full` are one atomic append, inside the same lock or transaction as the check, so concurrent appends can't both pass the boundary or slip in between. Any append that loses the race sees the new version, re-validates, and finds the run terminal. The ending append uses the reserve, which always holds enough to close the interaction, mark every unsettled attempt, end the run, and record late outcomes.

**Why `C + 1`.** At most `C` tool attempts (the tool-concurrency budget) and one model call can be in flight in a run at once; child runs have their own logs. The dispatcher enforces this, and the log refuses an intent that would exceed it. Each in-flight attempt needs at most two reserved slots: its outcome while settling, or an unknown marker followed by a late outcome. If a run ever allows parallel model calls, the `+ 1` becomes the model-call concurrency.

The constants live in code next to the event types. A test drives a fake run through every event-producing path (retries, approvals, questions, expiry, cancellation with a settle timeout, late outcomes) at the budget maximums and asserts that the log stays within the cap and the reserve suffices.

Illustration only, since budgets aren't set until the M1.7 baseline: `M` 50, `T` 100, `R` 3, `Q` 4, `B` 10, `C` 4 gives 1,320 ordinary events plus a reserve of 13.

**Size.** Each serialised event, envelope included, is at most 16 KiB; content goes in content records. Every payload field is bounded ([ADR 0016](0016-pydantic-domain-types.md#amendment-2026-11-28)), and a test builds each event type with every field at its maximum, filled with the characters that serialise largest, and asserts it fits. Measured with provisional bounds, the largest case is a tool failure with a 1,024-character error message, at 9,077 bytes (55% of the cap). The total size is bounded by the event cap times 16 KiB: 20.8 MiB in the illustration, against Temporal's 50 MB. Typical events are far smaller.

**Warning** at 80% of either cap, like a budget warning.

### Public stream

A projector turns the log into the public event stream. It is a pure function. Each internal event becomes zero or one public event: an event whose type isn't marked public is dropped. The projector publishes only fields explicitly allowlisted for each public event type. All other fields are omitted by default, including fields added to an event payload in future schema versions. Content references keep their IDs and digests but never bytes, and `trace_id` and `actor` aren't published. A public event keeps its internal `event_id` and `seq`, so `seq` in the public stream may have gaps. A gap means internal-only events were dropped, not that an event was lost; clients detect loss only through the cursor errors in the API. The public schema is the [API's](../design/api.md#event-envelope) and is versioned separately from internal payloads.

- **Cursors** are opaque strings that encode the run ID and `seq`, with a format version. They aren't signed: a cursor is never permission, and every stream request is authorised against the run independently.
- **Token deltas**, if streaming is added, go to live clients only. They carry no SSE `id`, so they never move a client's cursor and are never replayed; a reconnecting client receives the durable model-attempt outcome event, if one was recorded. Otherwise, it observes the subsequent failure, cancellation, or recovery through the durable event stream.
- **CloudEvents** was considered for the public envelope. It pays off when other systems consume our events; for SSE to our own clients it only renames fields. It is reconsidered when the first external event consumer appears.

## Consequences

- Every question about a run ("why did it end?", "did that tool run?", "what happened after the timeout?") is answered from one ordered record.
- Views must be kept in step with the log: in the same transaction from M2.1, with a property test in M1 that state from replay equals state from live transitions.
- Content can be deleted under retention without breaking history or digests.
- Every new event type must specify its replay effect (which state change it causes, if any) and its public projection (published or internal-only, and which fields), plus its count in the limit calculation, a golden fixture, and a size test. That cost is deliberate.
- HMAC keys must be kept for as long as records digested under them still have their bytes, so the key file is part of backup and restore.

## Revisit when

A real run hits the event cap without a bug behind it; a second entity needs its own history (a sign to look at event sourcing more broadly); the first external event consumer appears (CloudEvents); or M2.1's durability experiment picks an engine whose own history makes this log redundant.

## Amendment, 2026-12-25

**Milestone 1 saves each run to local files.** Where this section and the text above disagree, this section wins. It applies until M2.1, when PostgreSQL takes over.

**Why.** The log was to live in memory until M2.1, so nothing would be left once `agent ask` exits, while the roadmap's step 3 says every answer leaves a run history. Asking again doesn't bring a wrong answer back: two runs of the first 40 eval cases with Qwen3 4B, on the same prompt and settings, gave different wording for 11 answers. M1.9's per-answer feedback needs saved answers too.

**What is saved.** Two files per run, named by run ID, in `.data/runs/`, which Git ignores:

- **Events:** the run's event log. The rule above still holds: it carries IDs, counts, timings, and outcomes, never content. Replaying it rebuilds the run's state; it doesn't call the model again.
- **Content:** the question, the passages the model was given, the answer, its quotes with their check results, and the status.

Until M2.1, events carry no content references or digests. The run ID links the two files.

**On by default,** with `--no-save` to keep the run in memory only. A wrong answer is recognised only after it has been shown, so an opt-in flag would miss the runs worth keeping. The eval runner keeps its own results and doesn't write here.

**Content expires after 90 days,** the default above. `agent ask` deletes expired content files when it starts. Events stay until the owner deletes them.

**What this doesn't protect.** Content is plain text, readable by anyone who can read the folder, and passages from a private folder are copied into it. Keyed digests, integrity checks, and content records still arrive in M2.1. Before then, sensitive folders are asked about with `--no-save`.

**Old files.** Events follow the [versioning](#versioning) rules above. Content files carry a format version but no promise: until M2.1, a format change may make older ones unreadable, and they are refused with a clear message, never misread.

**Alternatives considered:**

- **Keep everything in memory.** No content stored early, but step 3 leaves nothing to look at, and M1.9 reopens the question.
- **Events only.** Replayable and holds no content, but can't show why an answer was wrong. This is the fallback if storing content turns out to be a mistake.
- **Content only.** Shows the answer, but there is no history to replay.

## Amendment, 2026-12-27

**Milestone 1 builds a smaller log first.** The rest of the design stands, and each part waits for the thing that needs it:

| Left out for now | Arrives with | Why it can wait |
|---|---|---|
| The public projector and its field allowlist | The API (M2.2) | Nothing outside the program reads events yet |
| The event cap and the reserve | The agent loop (step 4) | A run has about five events, and nothing in it repeats |
| Duplicate and conflicting appends | PostgreSQL (M2.1) | One program writes one file |
| `trace_id`, `correlation_id`, and `actor` | M2 | One user, one command, and no traces |

**Event types so far:** `run.accepted`, `run.started`, `run.completed`, `run.failed`, `model.requested`, `model.completed`, `model.failed`, `attempt.outcome_unknown`, `run.cancel_requested`, and `run.cancelled`. An event is one flat record: the fields of its payload sit beside those of the envelope.

**`model.requested` is at version 2.** It adds what a model's name leaves out: the digest of its package, the Ollama version, and the settings. The digest can change when only the packaging did, so a new one says where to look, not what is wrong. The question is asked even if Ollama can't give them. They are then left empty, as in version 1, and `agent show` says "not recorded". Version 1 needs no conversion: it loads as it is.

**Replay is stricter than the general rule.** Nothing in a run overlaps yet, so a model event is accepted only while the run is `RUNNING`. Late outcomes can't happen yet: stopping a run drops the connection, so no reply can arrive afterwards. Replay doesn't yet match each model reply to its request, because a run makes one call; that check arrives with the loop, also in step 4.

**How a run is saved:**

- The content file is written when the run starts, with the question alone, and again with the answer. The second time, a finished copy is swapped in, so a full disk, or killing the program, can't damage the first. A run that fails or is cut short keeps its question.
- A bug that stops a run is saved as `internal_error`, with a fixed message, because the error's own words could quote a document. Ctrl+C ends it as cancelled, unless the reply had already arrived: that run is saved as completed, with its answer. Killing the program leaves the history unfinished, and so does a full disk.
- An `UNVERIFIED` answer ends as `answered`, because the person was shown one. The status is in the content file.
- If a file can't be written, the answer still appears, with a warning, and nothing more is saved for that run. Writing on would leave a gap in its history.
- `agent show` replays the events before printing a run. A history that breaks the rules is refused, and so is a file that is damaged or from another version.
- The search time and the whole call to the model are worked out from the times of the events. Loading, reading the prompt, and writing the answer are the model server's own figures.
- A content file's age is the time since it was last written.

**Kept from the start,** because saved events stay until the owner deletes them: a version on every event, a saved example of each type that must keep loading, and refusal of versions newer than the code.
