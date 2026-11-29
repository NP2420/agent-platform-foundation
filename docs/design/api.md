# API and Event Protocol

**Status:** API-first is accepted. Paths and wire schemas are proposals, refined in M2.2.

## Boundary

The API is the only client boundary. A CLI, web inspector, IDE, or CI job is a thin client of the same commands, queries, and events; none of them reimplements the agent loop, authorisation, or tool execution.

Transport: HTTP/JSON for commands and queries, Server-Sent Events for run events. A Python SDK may wrap it. WebSockets only if a real bidirectional need appears.

## Endpoints

| Method and path | Purpose |
|---|---|
| `POST /v1/runs` | Create a run (agent version, input; `Idempotency-Key` header) |
| `GET /v1/runs/{run_id}` | A snapshot of the run's state, with the event version it reflects and a cursor for resuming the stream |
| `GET /v1/runs/{run_id}/events` | Stream and replay events (SSE) |
| `GET /v1/runs/{run_id}/steps` | Execution steps |
| `POST /v1/runs/{run_id}/cancel` | Request cancellation |
| `POST /v1/runs/{run_id}/approvals/{interaction_id}` | Approve or deny the pending approval |
| `POST /v1/runs/{run_id}/answers/{interaction_id}` | Answer the pending clarifying question |
| `GET /v1/threads/{thread_id}` | Thread metadata |
| `GET /v1/threads/{thread_id}/messages` | Paginated messages |
| `GET /v1/agents` | Configured agents and versions |
| `GET /health` | Liveness, with no sensitive detail |
| `GET /ready` | Dependency readiness |

## Creating a run

The client sends an agent version, a thread (or "new"), the input, and a small set of allowed options (not arbitrary model overrides), with an `Idempotency-Key` header ([idempotency](#idempotency-and-races)). The server resolves identity, tool scopes, and budgets from trusted configuration. Nothing in the request or the model output can raise privileges, deadlines, or budgets beyond policy.

## Triggers

Runs can also start from a schedule or an event (for example, a file appearing in a watched folder). A trigger calls the same create-run command, under its own explicitly scoped, audited principal and the same policy checks ([security](security.md#identity-m31)). It never gets a side door or the privileges of the user who configured it.

## Event envelope

```json
{
  "event_id": "01a21639-8c80-7c5d-ae7f-8091a2b3c4d5",
  "schema_version": 1,
  "run_id": "01a21639-7ce0-7a2b-bc4d-5e6f708192a3",
  "seq": 12,
  "type": "tool.completed",
  "recorded_at": "2026-11-26T05:00:00Z",
  "correlation_id": "01a21639-8c7f-7e10-9a3b-4c5d6e7f8091",
  "payload": {}
}
```

Public events are projected from the run's internal log ([ADR 0024](../adr/0024-run-history.md#public-stream)); this example shows the shape. There is no generic `causation_id`: an event that follows from another carries a typed reference in `payload`, such as the `attempt_id` that links an outcome to its intent or the `interaction_id` that links an answer to its question; ADR 0024 lists them.

Payloads are versioned and bounded. A public event keeps its internal `seq`, so a stream may skip numbers where internal-only events were dropped. A gap doesn't mean an event was lost. Raw prompts, credentials, file contents, and private tool output are not copied into events.

**Event types.** The public stream carries only the types [ADR 0024](../adr/0024-run-history.md#event-types) explicitly marks public; types are internal by default. That list is the only inventory, and this spec doesn't keep its own. Every type listed today is marked public, including `run.cancel_requested` and `attempt.outcome_unknown`. Three things clients sometimes expect are not events: steps are a view (`GET /v1/runs/{run_id}/steps`), budget exhaustion is `run.failed` with reason `budget_exhausted`, and an approved `approval.decided` is the authorisation for that call, with no separate `tool.authorized`.

## SSE delivery

- Each event's SSE `id` is an opaque cursor. Clients resume by sending it back unchanged in `Last-Event-ID` or the `after` query parameter, and never parse it.
- A malformed cursor, or one from another run, gets `400 invalid_cursor`. A cursor older than the retained history gets `410 cursor_expired`. Both come back as normal error responses before the stream opens; events are never skipped silently. In M1 nothing is pruned, so `410` can't occur yet.
- **Recovering current state.** The client reads `GET /v1/runs/{run_id}`. The state it returns is a snapshot as of one event version, and the response includes that version and the cursor for it. The client reopens the stream with that cursor; every event after it applies on top of the snapshot, and any `event_id` it has already seen is ignored. Clients never compute positions from public `seq` values.
- **Current state is not full history.** Reopening the stream without a cursor replays from the oldest retained event. Once older events have been pruned, that can't rebuild them: the snapshot is the only record of what came before.
- Clients use a fetch-based SSE client rather than the browser's `EventSource`, which can't read error bodies or send auth headers.
- Token deltas, if streaming is added, go to live clients only, without an SSE `id`, so they never move the cursor and are never replayed. A reconnecting client receives the durable model-attempt outcome event, if one was recorded. Otherwise, it observes the subsequent failure, cancellation, or recovery through the durable event stream.
- Ordering is guaranteed within a run only, never globally.
- Delivery is at-least-once, so clients must handle duplicates.
- Heartbeat and backpressure behaviour are defined.

## Idempotency and races

`POST /v1/runs` requires an `Idempotency-Key` header: a random string the client generates, at most 255 characters (for example a UUID). A request without one gets `400`. Keys are scoped to the authenticated principal and to this endpoint. The server stores the key, with a keyed digest (HMAC) of the validated request, in the transaction that admits the run, and keeps it for a configured window (provisional default 24 hours). The digest is computed from the canonical form of the validated request (its typed model serialised one fixed way), so key order, whitespace, and defaults filled in or omitted don't change it.

- **Same key, same request:** returns the original run in its current state; no second run.
- **Same key, different request:** `422 idempotency_key_reused`; nothing is created.
- **Concurrent duplicates:** the second request waits for the first to commit, then gets the original run. The wait is bounded by a database lock timeout (provisional default 5 seconds); past it, the request gets `409 idempotency_request_in_progress`, marked retryable.
- **Failed validation:** the request stores no key, so the client can fix it and retry with the same key.
- **After the window:** the key is forgotten, and reusing it creates a new run. The guarantee holds only within the window; clients must not treat a key as unique forever.
- **When the window starts:** when admission commits. A key whose admission hasn't committed can't expire or be removed, because cleanup sees only committed keys and measures from their admission time.

Cancel, approve, and answer follow the [interaction rules](runtime.md#interactions): an exact duplicate is acknowledged without being applied again, and a conflicting, stale, or mismatched one is rejected with a clear conflict. Tests cover two concurrent approvals, approval racing cancellation, and duplicate cancels.

**Interaction responses.** M2.2 owns the request and response schemas and status codes for approvals and answers. They must define:

- the accepted fields: an approval's decision (approve or deny) and an optional bounded reason; an answer's text, stored as a content record;
- the responder check: the caller must be an authorised responder for that run and interaction;
- success, which returns the resulting run snapshot and version, and an exact duplicate, which returns the same response without applying anything again;
- distinct errors for an expired interaction, a stale or unknown one, one already decided differently, and a run whose state no longer allows it.

## Exposure

Binds to loopback by default. Localhost is not a trust boundary in itself: consider other local processes and CSRF from browsers. Any non-loopback binding requires authentication, TLS, and explicit configuration. Authentication, tokens, sessions, CSRF for cookie sessions, and browser-origin and `Host` checks are in the [security spec](security.md#identity-m31).

## Errors

A stable machine-readable code, a safe human message, a correlation ID, a retryable flag, and optional validation details. Never stack traces, absolute paths, secrets, or raw provider errors.

## Versioning

The URL path and the event schema are versioned independently. Prefer additive changes, contract-test them, and document deprecations. If SDK types are generated, generate them from the schemas; the SDK is never the only definition of the contract.
