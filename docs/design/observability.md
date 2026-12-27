# Observability, Audit, and Retention

**Status:** Accepted 2026-11-27; M1.2 telemetry controls added 2026-11-28 (the telemetry facade, the log processing order, span exception settings, and the leak tests, from the M1.2 design review). Nothing here is built yet. Since the [2026-12-21 reorder](../project/roadmap.md#build-order), logs, traces, and the trace viewer arrive in M2.3 and chained audit records in M2.1; dates below that say M1 are the original plan. Decisions come from the [decision audit](../research/2026-11-27-decision-audit.md) (A13, A14, A15).

Four separate records, each with its own job:

| Record | Answers | Authoritative? |
|---|---|---|
| The run event log (step records are views of it) | What did this run do, in order? | Yes, for runs ([ADR 0024](../adr/0024-run-history.md)) |
| Audit events | Who was allowed or denied what, and can we show it wasn't altered? | Yes, for security facts |
| Traces | Where did the time go, and what operations and metadata were associated with each model and tool call? | No: diagnostic, sampled later, expires |
| Logs and metrics | What is the process doing, and is it healthy? | No: diagnostic, expires |

Diagnostics can be lost without losing the truth. Nothing that a decision or an audit depends on lives only in a trace or a log.

## What is recorded

**Metadata and digests by default.** Records carry IDs, sizes, counts, timings, outcomes, model and tool names from the registry, and content digests. They never carry raw prompts, model output, tool payloads, file contents, headers, cookies, or secrets.

**Debug capture** of raw payloads is opt-in per run, available only to the owner, and never enabled for restricted-classification content. Turning it on or off is an audit event. Captured content is stored only as content records ([ADR 0024](../adr/0024-run-history.md#content-records)), never in logs or spans. Each captured record is its own copy, never shared with ordinary content, and carries its retention class and expiry, set when it is created: 7 days later, whatever the run's retention or any other reference. Spans carry only the content reference and metadata. The trace viewer links a step to its captured content through an application endpoint that authorises the requesting user itself; a content ID is an identifier, never a capability, so knowing one grants nothing.

## The telemetry facade

Application code logs and traces only through one facade module. The `domain` package never logs or traces at all; an AST test enforces it ([dependency rules](architecture.md#dependency-rules)).

- **Telemetry never breaks a run, and never hides its errors.** The facade catches `Exception`, and only `Exception`, from the telemetry operations it calls synchronously: creating, enriching, and ending spans, processing and writing log lines, and export when the configured span processor exports synchronously as a span ends. With a batch processor, export runs later on the SDK's background thread, where no exception reaches the facade; the logging handler below contains those failures. Neither path exposes exception text or a traceback. Cancellation, `KeyboardInterrupt`, and `SystemExit` still propagate. An exception raised by the work inside a span passes through unchanged. structlog lets a failing processor's exception reach the caller, so without the facade a logging bug would fail the run.
- **Metadata only, by allowlist.** Each approved field name comes with its permitted source: a tool or model name from the registry, an ID, an enum value, a count, a duration. A caller-supplied string isn't safe just because its field name is approved. A log call accepts only approved field names and scalar values of safe types (`str`, `bool`, `int`, finite `float`, `None`; IDs and times are converted to strings by the facade). Caller-supplied containers and anything else are dropped and counted, never handed to a renderer to turn into a string. The one structured value is the traceback the facade itself builds, which goes through the same recursive redaction and strict JSON rendering. Redaction is a second line of defence, not the way content is kept out.
- **No raw fallback.** When a telemetry operation fails, the record is dropped and a counter is incremented, labelled only by a stage from a fixed set. The facade never falls back to printing the event, its fields, or the exception's text; at most one fixed, rate-limited message naming the stage goes to stderr. The fallback is best-effort and non-recursive: a failure to count or to write to stderr is ignored, and the fallback never logs through the facade.
- **OpenTelemetry's own logging is contained.** The SDK reports exporter failures through Python's `logging` with the exporter's exception attached, and an exporter's error message can echo what it was sending. The `opentelemetry` loggers therefore get a dedicated handler, with propagation off, that writes one fixed line with the logger name and the exception's class only, never its message or traceback, and counts it like any other telemetry failure.
- **Span attribute values** are accepted only as exact built-in types, checked with `type(value) is ...`: `bool` first, then `str`, `int`, and `float`. Subclasses are rejected. Any other value is dropped, never converted to a string, and the drop is counted without recording the value. The SDK isn't the gate: OpenTelemetry 1.45.2 accepted a `dict` and a NaN as attribute values in our check.
- **Additional safeguards:** non-finite floats and integers outside the signed 64-bit range are rejected. The facade truncates strings to a provisional 1,024 characters and counts the truncation; the SDK's attribute length limit is configured to the same value as a second layer.

## Logs

- **structlog**, rendered as one JSON object per line to stdout. The deployment decides where stdout goes.
- **Fields on every line:** timestamp (UTC, ISO 8601), level, event name, logger, and, when present, `run_id`, `step_id`, `correlation_id`, `trace_id`, `span_id`.
- **Trace correlation:** a processor copies `trace_id` and `span_id` from the active OpenTelemetry span into each line, so a log line leads to its trace and back.
- **Processing order,** fixed, with nothing adding data after redaction:
  1. **Context:** timestamp, level, logger, run and correlation IDs, and the trace correlation below.
  2. **Exception formatting:** a structured traceback with each exception's type and frames (file, line, function), and never local variables. A message is included only for exception types in an explicit registry of approved application errors, matched by exact type, whose messages are sanitised by construction; every other exception's message is omitted, including in chained causes, contexts, and exception-group members. structlog's default traceback formatter includes each frame's locals, which in our check put a function's secret argument into the log line, so it is configured with `show_locals=False`. It also renders chained and grouped exceptions' messages, so the omission applies throughout the structure.
  3. **Redaction:** drops keys on a denylist (`authorization`, `cookie`, `password`, `token`, `api_key`, and others) and masks values that match secret patterns. It walks nested mappings and sequences, and covers every string, including the formatted exception's message.
  4. **Rendering:** one JSON object per line, as strict JSON (`allow_nan=False`). The renderer refuses any value that isn't plain JSON, including non-finite numbers, and the facade drops and counts that record. structlog's `JSONRenderer` otherwise converts unknown objects with `repr()`, which in our check put a secret held inside an object into the log line after redaction had run.
- **Event names** are stable identifiers (`model.call.completed`), not sentences, so they can be counted and searched.
- **Levels:** `info` for lifecycle facts, `warning` for handled anomalies (a retry, a budget at 80%), `error` for failures needing attention. Nothing per-token or per-chunk is logged at `info`.

## Traces

- **OpenTelemetry SDK** from M1.2. With no exporter configured, spans go nowhere and cost almost nothing; tests never need a collector.
- **Spans**, one per causal operation: `api.request` → `agent.run` → `context.build`, `model.generate`, `policy.evaluate`, `tool.execute`, `approval.wait`, `input.wait`. New span names are added here first.
- **GenAI semantic conventions** on `model.generate`: the pinned version's attributes for operation, provider, model, token usage, and finish reason. The conventions are still in Development, and in June 2026 they moved to their own repository (`open-telemetry/semantic-conventions-genai`). So the version is pinned in code, and every attribute name lives in one module, making a rename a one-file change.
- **Export:** OTLP over HTTP/protobuf (Langfuse's endpoint doesn't accept gRPC). The app exports straight to the trace viewer; an OpenTelemetry Collector goes in between only when there are two destinations.
- **Content:** spans follow the metadata rule above, with debug capture on or off. Captured content is referenced, never copied in.
- **Exceptions:** every span the application starts or enters, parents included, uses `record_exception=False` and `set_status_on_exception=False`; the facade is the only way to start or enter one. That matters because the defaults also apply to `use_span` and to a parent span the exception propagates through: in our check, a parent with default settings recorded the message even though its child had both settings off. Auto-instrumentation is added only if it can be configured the same way. On failure the facade sets the status to error, with no description, and the `error.type` attribute: our stable error code where one exists, otherwise the exception's class name, bounded in length and never the message or a traceback. That is the only failure signal on a span. With the defaults, OpenTelemetry 1.45.2 copied the exception's message into a span event and the status description in our check.

## Metrics

Run counts and durations, model and tool latency and errors, in-flight work, approval and input waits, retries, and budget exhaustion. Labels stay bounded: never run IDs, prompts, paths, user IDs, or names taken from untrusted input. Metrics are exported over OTLP from M2.3 to Prometheus 3, which receives OTLP natively. Its receiver is off by default and is enabled only on the Compose network, because Prometheus has no authentication. Until then, metrics can be derived from logs.

## Trace viewer (M2.3)

An LLM trace viewer is how runs get read during error analysis, so it arrives in M2, not with the enterprise work. M2.3 runs Langfuse and Phoenix, each as an optional Compose profile, on the same traces, and picks one. The criteria:

- it renders our `gen_ai.*` spans and nested agent steps without custom code;
- a 30-step run is readable: timings and token counts per step, with links to captured content through the owner-authorised view;
- it links eval results to the traces behind them;
- its resource cost on this laptop is acceptable, measured. Langfuse's self-hosted stack runs several services; Phoenix can run as one container.

The choice and its measurements go in an ADR. Until M2.3, traces can be printed with the console exporter.

## Audit trail

**Audited actions:** policy decisions (allow and deny), approvals requested and decided, tool invocations with side effects, reads of `restricted` files, content sent to a hosted model (by classification and size), debug capture changes, configuration and grant changes, authentication events (from M3), retention deletions, and administrative corrections.

**Record:** sequence number, timestamp, actor (user or system component), action, target, outcome, run and step IDs where relevant, a payload digest, the previous record's hash, and this record's hash.

**Protections, in order of value** ([audit A13](../research/2026-11-27-decision-audit.md#a13-hash-chained-audit-trail--keep-rescope)):

1. **Append-only.** From M2.1, an `audit_events` table where the application's database role has `INSERT` and `SELECT` only. No code path updates or deletes a record; retention deletion runs under a separate role.
2. **Hash chain.** Each record's hash covers its canonical serialisation (sorted keys, UTF-8 bytes, fixed number and timestamp formats) plus the previous hash. A verifier recomputes the chain and reports the first break. The chain is a pure domain function, tested with Hypothesis. Each record is stored as the exact bytes that were hashed (the JSONL line in M1, a `bytea` column from M2.1), and the verifier hashes the stored bytes. What it guarantees depends on the anchor:

   - **Unanchored records** (all of them until the first anchor, and afterwards those appended since the latest one): a change that leaves later hashes as they were is detected. The chain can't show that its history is complete, so truncating the end goes unnoticed, and an administrator who rewrites a record and recomputes every later hash produces a different chain that still verifies.
   - **Anchored records:** any change to a record covered by an anchor, including truncation and rewriting, is detectable, provided the anchor itself stays independently protected and available for verification.

   Typed columns alongside the bytes are untrusted query projections, not audit facts. Checking the rows a filtered query returns can catch a false value in those rows, but not a record the filter wrongly left out because its projection was altered. So an audit query whose completeness matters either verifies the projections across its full authoritative scope before filtering, or evaluates the query against verified canonical records. That scope is the whole chain, or a contiguous range of it whose boundaries are verified through the chain itself; it is never selected using the unverified projections. JSONB is never used for the chained record: PostgreSQL reorders its keys, keeps only the last of duplicate keys, and drops whitespace, so the stored form would no longer be what was hashed.
3. **Anchor.** From M2.1, the head hash is written periodically to a location the database admin can't edit, such as a signed commit in a separate private repository. The mechanism is chosen in M2.1.

**Milestone 1:** records are chained and appended to a local JSONL file under the data directory; M2.1 migrates them to the table, chain intact.

**What it claims:** tamper-evident against the application and anyone without database admin rights, for changes that leave later records as they were. Until the first anchor (M1.5 to M2.1), and for records appended since the latest anchor, it can't prove completeness or stop an administrator rewriting the unanchored part. Records covered by an anchor are protected against changes and truncation by an admin. It is not tamper-proof, and the docs don't say it is.

## Retention

Defaults; every value is configurable.

| Data | Default | Basis |
|---|---|---|
| Audit events | At least 12 months, the latest 3 months searchable; not deletable by the application role | PCI DSS v4.0.1 10.5.1, a common baseline outside payments too |
| Run events and step records | Kept with the run; deleting a run keeps its audit facts | [Data model](data-model.md#retention) |
| Messages | 90 days | Owner decision, 2026-11-27 |
| Content records | Bytes follow the owning message or run (90 days to start), kept until the last retained reference expires; explicit deletion removes them at once. Minimal metadata and the digest are kept | [ADR 0024](../adr/0024-run-history.md#content-records) |
| Local run content (until M2.1) | 90 days, or until deleted by hand | [ADR 0024 amendment](../adr/0024-run-history.md#amendment-2026-12-25) |
| Debug payload capture | Off; when on, stored as content records that expire 7 days after creation, whatever their references | Owner decision, 2026-11-27; storage 2026-11-29 |
| Traces | 30 days | Owner decision, 2026-11-27 |
| Application logs | 14 days | Owner decision, 2026-11-27 |
| Artifacts | Until deleted by the owner; per-user quota | Owner decision, 2026-11-27 |
| Eval results | Public set in Git indefinitely; private set in `evals/private/` until the owner deletes it | [ADR 0017](../adr/0017-eval-first.md) |

A retention job is itself audited: what it deleted, by count and time range, never by content.

## Testing

- **Leak tests,** six, each asserting on what actually leaves the process:
  1. Known secrets and the values of sensitive keys never reach rendered log output.
  2. Exception messages: a sentinel secret in an approved application error's message is redacted in the output; a sentinel in an unapproved exception's message, its chained cause, or an exception-group member never reaches the output at all.
  3. Spans never contain exception text in attributes, events, or status; `error.type` is the only failure signal.
  4. A sentinel placed in fake prompts, outputs, and tool arguments and results never appears in logs, spans, metrics, or public events, with debug capture on and off, including when a failure puts the sentinel into an exception message.
  5. A failing processor or exporter never causes raw events or sensitive data to be dumped through a fallback path. The test uses the configured span processor and captures the SDK's own logging as well as the facade's stderr output.
  6. Denylisted values never appear in final rendered log lines or exported span attributes, checked on the final output, not on what the redactor received.

  Tests 1 and 6 are deliberately separate: the first checks that secrets are recognised and redacted, the second that nothing denylisted crosses the output boundary by any route.
- **Unrenderable values:** an object whose `repr()` contains a secret, alone and nested inside an allowed-looking structure, is dropped and counted, and the secret never reaches stdout or stderr. NaN and infinity in a log value are refused.
- **Debug capture:** with capture on, the captured content is readable by its owner through the authorised endpoint, refused to another principal and to anyone holding only its content ID, and gone 7 days after capture even while the run is retained. Afterwards a read reports it as deleted, its tombstone keeps exactly the metadata ADR 0024 lists, and the run's event history is unchanged.
- **Span exceptions, nested:** a child span raises inside a parent, and neither span carries exception text.
- **Span attributes:** exact types; booleans; a custom subclass of `int` and of `str`; unsupported containers; NaN and both infinities; both 64-bit integer boundaries and one value beyond each; strings at and beyond the length cap. Every drop and truncation is counted without recording the value.
- **Audit chain truncation:** removing the newest records is detected only against an independently anchored head, and the test checks exactly that, not just that the remaining chain verifies.
- Correlation: a log line inside a span carries that span's IDs; one outside carries none.
- Audit chain: Hypothesis stateful tests for append and verify; every interior tamper kind detected; canonical serialisation stable across runs and platforms; typed columns that disagree with the stored bytes are caught before a query result is used, and a record whose typed projection was altered can't be silently left out of a query whose completeness matters.
- Spans: a fake-model run produces the expected span tree with the pinned GenAI attributes.
- Retention: the job deletes only expired records of each type and audits itself.
