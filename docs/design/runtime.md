# Runtime and Orchestration

**Status:** The run lifecycle below (states, endings, transitions, deadlines, cancellation, interactions, and concurrency) was agreed in the M1.2 design review on 2026-11-28. The rest is proposed. Internal types and serialisation follow the [ADR 0016 amendment](../adr/0016-pydantic-domain-types.md#amendment-2026-11-28). The durability mechanism is chosen in M2.1 ([ADR 0018](../adr/0018-durable-execution-decided-in-m2.md)). The scheduler and plan schema are finalised in M4.2.

## Runtime responsibility

The runtime executes one bounded run. It builds context, calls the model, normalises the response, validates and authorises tool requests, dispatches them, updates state, and decides when the run is done. It does not grant permissions, run arbitrary code, or allocate unbounded resources.

## Synchronous domain, asynchronous runtime

The domain layer (types, the run state machine, policy decisions, budget accounting) is synchronous and does no I/O, so it can be tested exhaustively without an event loop. The runtime around it is asynchronous: model calls, tool calls, timers, and cancellation run on `asyncio` under a `TaskGroup` that owns every task it starts. A `TaskGroup` gives ownership (every task is awaited or cancelled with the run), not a limit: the tool-concurrency cap is a per-run `asyncio.Semaphore` sized to the budget, acquired before a tool attempt's intent is recorded and released after its outcome is recorded, and the event log also refuses an intent that would exceed the cap ([ADR 0024](../adr/0024-run-history.md#limits)). The runtime calls into the domain to decide; the domain never awaits.

## Run inputs

- run ID and owning thread;
- agent configuration version (persisted with the run, so later edits never change a run already in progress);
- user input or trigger payload;
- caller identity;
- budget and deadline;
- allowed tool set;
- model profile or routing policy;
- correlation and idempotency IDs.

## The loop

The loop is ReAct-style: the model reasons, proposes an action (a tool call, a question to the user, or a final answer), the runtime carries it out under policy, and the observation goes back into context. Tool calls arrive either as native tool calls or as schema-constrained JSON, depending on the profile ([model spec](models.md#tool-call-methods)); the loop is the same for both.

```text
while run is RUNNING and budget remains:
    check the deadline (before every model call, dispatch, or resume)
    context  = context_manager.build(run, budget)
    profile  = router.select(task, context, policy)
    record model.requested (attempt intent)
    response = gateway.generate(profile, context, recorder)
    record model.completed or model.failed (attempt outcome)

    if response is final:
        check output policy, persist message, complete run

    elif response asks the user a question:
        if clarification cap not reached: persist question, move to WAITING_INPUT
        else: tell the model to answer with stated assumptions, or abstain

    elif response has tool calls:
        for each call: record tool.requested, validate, ask policy
        record each denial; denied calls are never dispatched
        if any call needs approval: dispatch nothing yet;
              request approvals one at a time, as below
        then: dispatch the allowed and approved calls under the
              concurrency cap, persist outcomes, append results

    else: handle refusal, provider error, or malformed response explicitly

on a limit: end FAILED with deadline_exceeded or budget_exhausted
```

**The first loop is smaller.** It has one tool, search, and it only gathers passages. A separate short call asks the model what is missing. Answering and checking quotes stay as they are in the fixed pipeline, so a comparison shows what the searches did.

**Its search limit doesn't fail the run.** At the limit, the loop answers with what it has. In a [trial](../research/research-log.md#2026-12-28-can-the-local-model-search-again), the model wanted another search for 21 of 40 questions, so failing there would lose half of them. The time limit still ends the run with `deadline_exceeded`.

This is illustrative. The exact ordering and transaction boundaries are designed with the code. The fixed rule: persist intent before any external side effect, then persist the outcome, and reconcile when the outcome is uncertain.

**Context layout.** `context_manager.build` puts what is identical across calls first (system prompt, tool schemas, policy text) and what changes last (retrieved passages, history, the new message). Run IDs, timestamps, and other per-run values never go in that stable prefix. A local model server reuses its work for an exactly matching prefix while the model stays loaded, so each step after the first starts faster; the reuse also needs a constant context size, which profiles already fix. Measured through time to first token ([research log](../research/research-log.md#2026-12-19-agent-stack-production-review)).

**Model attempts.** The runtime records `model.requested` before each provider invocation and `model.completed` or `model.failed` after it, and acts on a response only once its outcome is recorded. If the gateway retries internally, it reports every attempt through the recorder port the runtime passes in, so each retry has its own `attempt_id` and events. The gateway never writes to the database and never hides a retry ([architecture](architecture.md#components)).

**Tool calls in one response.** If any call in a response needs approval, nothing from that response is dispatched until every approval is settled, so nothing runs before a human has reviewed what needs review. Approvals are requested one at a time, preserving the one-pending-interaction rule. Each approval is bound to its exact proposed call (the tool, its version, and a digest of its validated arguments), so the call can't be altered between approval and execution; the dispatcher checks the binding. Each approval also shows the rest of the batch, every item labelled: `pending decision` (the call this approval asks about), `needs approval` (waiting for a later approval), `allowed`, or `denied by policy`; calls already decided show `approved` or `denied by user`. When all are decided, the allowed and approved calls are dispatched; calls denied by policy or by the user are never dispatched, and their denials go back to the model with the results. An approved decision (`approval.decided`) is the call's authorisation; no separate `tool.authorized` is recorded for it. If an approval expires or the run is cancelled while waiting, nothing from the batch is dispatched.

## Normalised model response

The provider adapter returns content blocks, zero or more tool-call proposals, a finish reason, usage (reported, estimated, or unavailable), provider and model metadata, and a structured error on failure. Provider-specific extras go in a bounded opaque field. Capability differences are kept visible, not flattened away.

## Run lifecycle

Eight states. A state exists only if the system behaves differently in it.

| State | Meaning |
|---|---|
| `QUEUED` | Accepted, not started |
| `RUNNING` | The only state that may call the model or dispatch work |
| `WAITING_APPROVAL` | Blocked on a human decision about one pending tool call |
| `WAITING_INPUT` | Blocked on the user's answer to one clarifying question |
| `CANCELLING` | Cancellation requested while work was in flight; no new work starts while it settles |
| `COMPLETED` | Terminal: the run reached a deliberate conclusion |
| `FAILED` | Terminal: an execution fault, a limit, or an expired approval |
| `CANCELLED` | Terminal: orchestration stopped after a cancellation request |

`WAITING_EXTERNAL`, for a defined external signal, is added only when something needs it.

**Milestone 1 builds six of the eight.** `WAITING_APPROVAL` and `WAITING_INPUT` arrive with approvals and questions in M3.2, along with `wait_expired` and their rows in the tables below. Until then nothing in a run waits for a person.

### Endings

A run's lifecycle is one discriminated union, so its status and the details of how it ended can't disagree, and invalid combinations can't be constructed or stored:

| Variant | Carries |
|---|---|
| `Active` | One of the five non-terminal statuses, and nothing else |
| `Completed` | An `outcome`, required |
| `Failed` | A `failure`, which is exactly one of `ErrorFailure` (reason `error`, with structured error details: class from the table below, a stable code, a sanitised message) or `LimitFailure` (reason `deadline_exceeded`, `budget_exhausted`, or `wait_expired` for an expired approval, and no error details) |
| `Cancelled` | `requested_by`: `user`, `admin`, or `system` |

**Completed outcomes.** Completion means a deliberate conclusion, not necessarily that the request was fulfilled:

- `answered`: a substantive answer was produced.
- `abstained`: the evidence was not enough to support an answer.
- `refused`: the model deliberately declined.
- `policy_blocked`: runtime or policy enforcement prevented the response or action. A policy block the model can recover from doesn't end the run, and a user denying an approval is not a policy block.

Evals and dashboards keep the four apart; a correct abstention never counts as an execution failure. `FAILED` is for faults, limits, deadlines, and expired approvals. Code that handles a lifecycle uses `match` with `assert_never`, with a separate inner `match` for `failure`, so Pyright proves every case is handled.

Terminal states never change. An administrative correction is a separate record; the original ending stays visible.

### Transitions

The table is data in the code, and the transition tests are generated from it.

| From | To | Allowed details | Trigger |
|---|---|---|---|
| `QUEUED` | `RUNNING` | — | A worker starts the run |
| | `CANCELLED` | `requested_by` | Cancel |
| | `FAILED` | `deadline_exceeded`, `error` | The deadline passed before it started, or it couldn't start |
| `RUNNING` | `WAITING_APPROVAL` | the pending interaction's ID | A tool call needs a human decision |
| | `WAITING_INPUT` | the pending interaction's ID | The model asks the user a question |
| | `CANCELLING` | `requested_by` | Cancel, before `deadline_at` (after it, the cancel is acknowledged as settling toward `FAILED(deadline_exceeded)`; see [Deadlines and waits](#deadlines-and-waits)) |
| | `COMPLETED` | any of the four outcomes | A deliberate conclusion |
| | `FAILED` | `error`, `deadline_exceeded`, `budget_exhausted` | A fault or a limit |
| `WAITING_APPROVAL` | `RUNNING` | a decision for the pending interaction ID | Approved, or denied: a denial is returned to the model as information |
| | `CANCELLED` | `requested_by` | Cancel; the pending interaction is closed as withdrawn |
| | `FAILED` | `wait_expired`, `deadline_exceeded`, `error` | The approval wait expired, the run deadline passed, or an internal fault |
| `WAITING_INPUT` | `RUNNING` | an answer for the pending interaction ID, or the interaction closed as expired | The user answers, or the question expires unanswered and the model is told no answer came |
| | `CANCELLED` | `requested_by` | Cancel; the pending interaction is closed as withdrawn |
| | `FAILED` | `deadline_exceeded`, `error` | The run deadline passed, or an internal fault |
| `CANCELLING` | `CANCELLED` | `requested_by`, kept from the request | In-flight work settled, or the settle timeout passed |
| | `FAILED` | `error` | An internal fault while settling |

A queued run that fails or is cancelled moves straight to its terminal variant. It never passes through `RUNNING`, so it has no attempts and nothing to settle.

Everything else raises an error, including `budget_exhausted` from a state that spends nothing, `wait_expired` from anywhere but an approval wait, `COMPLETED` from anywhere but `RUNNING`, and any move out of a terminal state. `RUNNING` never goes straight to `CANCELLED`, because only `RUNNING` can have work in flight. A run may enter a waiting state only when every dispatched operation has a recorded outcome, so a cancelled idle run has nothing to settle. A repeated cancel is not a transition: the layer above returns the current state.

After a terminal state, the run's event log accepts only one kind of append: a late outcome for an attempt that already has a recorded intent, marked as late. It never changes the lifecycle. Every other append to a terminal run is rejected. That keeps the ending fixed while preserving what actually happened, which reconciliation needs.

An attempt has at most one outcome event, keyed by its `AttemptId`. Whenever a run ends with an attempt still unsettled, for any reason (a settle timeout, a deadline, a budget, a fault, or a full event log), that attempt gets an "outcome unknown" marker in the terminal append ([ADR 0024](../adr/0024-run-history.md#appending)). The marker is a separate event and not an outcome, so a late outcome can still be recorded exactly once afterwards; a second outcome for the same attempt is a duplicate, acknowledged and not stored again. Nothing is rewritten: the step view derived from the log shows the intent, the marker, and the late outcome together.

### Deadlines and waits

One clock. Every run stores an absolute UTC `deadline_at`, which keeps counting through queue time, execution, and human waits. Each wait expires at `wait_expires_at = min(now + wait_timeout, deadline_at)`. A human wait never extends a run's lifetime: runs that need long approval windows are configured with longer deadlines. `deadline_at` and every `wait_timeout` are required and finite, with configured maximums, so "no limit" can't be expressed; their provisional values follow the budget defaults below.

**Checked before new work.** The deadline is checked before every model call, every tool dispatch, and every resumed execution; past it, nothing new starts.

**A limit with work in flight.** `RUNNING` can reach its deadline, or run out of a hard run-level budget, with model or tool attempts still in flight. No new state is needed; both reuse cancellation's settling:

- No new model call or tool dispatch starts.
- Cancellation is requested for in-flight attempts where the transport supports it. A cancellation request doesn't prove the remote operation stopped.
- Settling is bounded by the same settle timeout as cancellation.
- When everything has settled or the timeout passes, one atomic append records an `attempt.outcome_unknown` marker for each unresolved attempt and the transition to `FAILED(deadline_exceeded)` or `FAILED(budget_exhausted)`. If both limits are reached, `deadline_exceeded` takes precedence.
- Genuine late outcomes are appended afterwards and never reopen the run.

The run stays `RUNNING` while it settles, so a run can end up to one settle timeout after its limit. Concurrency limits are not run limits: a call waiting for a free slot is backpressure, never a failure.

**Deadline versus cancel.** The deadline check and the `RUNNING` to `CANCELLING` transition run under the same per-run lock (the same compare-and-set from M2.1), so they can't race. A cancel that arrives after `deadline_at` is not a successful cancel: it is acknowledged as already settling toward `FAILED(deadline_exceeded)`.

**When a wait expires:**

- **Approval:** the run ends `FAILED`, with `wait_expired` if the wait timeout came first, or `deadline_exceeded` if the deadline came first or they tie. An expired approval never continues without a human.
- **Clarifying question:** if the deadline has also been reached, the run ends `FAILED(deadline_exceeded)`. Otherwise it returns to `RUNNING`, the question is closed as expired, and the model is told that no answer came, so it answers with its assumptions stated or abstains, as when the clarification cap is reached. If the deadline passes before the model is called again, the run ends `FAILED(deadline_exceeded)` before any model call.
- **Bounded:** an expired question counts against the clarification cap, and after one expired question the run asks no more questions, since the user is evidently not there. Every wait is also bounded by the deadline.

**What fires expiry.** In M1 a timer owned by the runtime's `TaskGroup` performs the expiry transition; from M2.1 a durable timer does, so expiry survives restarts. Correctness never depends on the timer being punctual: a response arriving after `wait_expires_at` is rejected against the clock even if the expiry hasn't been committed yet, and the expiry transition competes with a late response through compare-and-set like any other race.

When limits are detected together, `deadline_exceeded` is reported before `budget_exhausted` and before `wait_expired`. Precedence only resolves simultaneous detection; it never overrides an ending already committed.

### Interactions

Every pending approval or clarifying question has its own `InteractionId` ([identifiers](architecture.md#identifiers)). A response is applied only if it matches the run ID, the pending interaction ID, the interaction type, the current state, and an unexpired wait, and comes from an authorised responder. Until M3.1 the only responder is the run's local principal.

- An unknown, stale, expired, mismatched, or unauthorised response never resumes a run; it is recorded without changing the run's state.
- **The interaction ID is the idempotency key** for approvals and answers: one decision per interaction, ever. An accepted decision can't be overwritten. An exact duplicate (the same interaction ID, decision content, and responder as the accepted decision) is acknowledged without being applied again; anything else for that interaction is rejected.
- A run waits on exactly one interaction at a time. A model response that mixes a question with tool calls is resolved by orchestration (designed in M1.8), never by a second concurrent wait.

### Concurrency and conflicts

Every transition names the state it expects, the run version it expects (the run's last event sequence number), and, where relevant, the pending interaction ID. The first atomic commit wins. A losing transition returns a typed `TransitionConflict` rather than raising. What happens next depends on why it lost:

- **Only the version moved** (another event was appended while the state still allows the command): the caller re-reads and validates the command again from scratch against the new snapshot, for at most three attempts before returning the conflict to its own caller, so contention can't loop. A cancel re-decided this way may change path, for example from a direct `CANCELLED` to `CANCELLING` because work was dispatched meanwhile.
- **The command no longer applies** (the run is terminal, isn't waiting on that interaction, or the move is now illegal): it returns at once as moot, with no retry.
- **The response itself is invalid** (unknown, stale, expired, mismatched, or unauthorised interaction): it returns at once as rejected, with no retry, and is recorded as described below.

A command never reapplies the same change blindly, and a stale answer is never applied to a newer interaction.

The state change and its event are appended in one atomic step. In M1 that is one synchronous call, with no `await` inside, behind a per-run lock; in M2.1 it is a database compare-and-set in the same transaction as the event insert.

Rejected attempts are not run events, so they don't advance the run's version. Stale, unknown, or unauthorised interaction responses are security facts and go to the audit trail (from M2.1; logged until then). Benign conflicts from ordinary races are logged as warnings and counted.

### Lifecycle rules

- **Validation before admission.** A request is validated and admitted before a run exists. A rejected request creates no run and no history, so every run represents an accepted request. Validation failures during execution are ordinary failures.
- **Worker loss is not a state.** There is no `ORPHANED` or `WORKER_LOST`. Ownership, leases, heartbeats, and recovery are execution infrastructure, from M2.1; a run may stay `RUNNING` while its ownership is recovered.
- **One pending interaction at a time**, as above.

### Retrying a run

A retry is a new run with its own `RunId`, history, budget, and ending, linked to the original by `retry_of`. The original never reopens. The retry keeps the original request and configuration and records any change explicitly. It never blindly repeats external side effects: idempotency keys and reconciliation still apply. Worker recovery is different: it resumes the same run and creates nothing new.

## Clarification

The model asks the user a question through a reserved `ask_user` action, never as free text that the runtime has to guess at. Questions are limited per run by a configurable cap, default 4. Once the cap is reached, or after a question expires unanswered, the model has to answer with its assumptions stated, or abstain. Every question asked counts against the cap, whether it is answered or expires. A question withdrawn by cancellation ends the run, so it never affects a later question; a retry is a new run with a fresh cap. The question count goes on the run's trace, and the eval reports how often the agent asks when it didn't need to ([decision audit, A17](../research/2026-11-27-decision-audit.md#a17-clarification-cap--keep-the-cap-measure-over-asking)). A cancelled `WAITING_INPUT` run ends `CANCELLED`; an expired question returns the run to `RUNNING`, as described under [Deadlines and waits](#deadlines-and-waits).

## Steps, attempts, and events

- **A step** is a logical unit of work: one model call, one tool call, one approval decision, or one user answer. It keeps its `StepId` across retries.
- **An attempt** is one execution of a step, with its own `AttemptId`. A model step retried twice has three attempts.
- **An event** is an immutable record of something that happened, appended to the run's log.

Step and attempt records are views computed from the run's event log ([ADR 0024](../adr/0024-run-history.md)), not separate sources of truth, so they never disagree with it. A step record holds the step ID, run ID, kind, a digest of its inputs, its attempts, an outcome (succeeded, failed, cancelled, or unknown), timings, and usage where measured. Milestone 1 computes them in memory; M2.1 persists them using the mechanism [ADR 0018](../adr/0018-durable-execution-decided-in-m2.md) selects.

**Recovery.** After a restart, recovery first finds every attempt with a recorded intent and no outcome. Each one is treated as unknown, never as not done, and its side effect is reconciled with the remote side's idempotency key or a status check, and the result recorded. Only then does the run resume, retry the step, or fail. Resuming from the last completed step is never assumed to be safe on its own.

## Error classes

| Class | Handling |
|---|---|
| Invalid request, configuration, or schema | Permanent. No retry. |
| Authorisation denied | No retry without a changed grant |
| Model refusal or policy block | A normal outcome, not a fault. When it ends the run: `COMPLETED` with `refused` or `policy_blocked`. |
| Rate limit or transient provider error | Bounded backoff, where safe |
| Provider timeout or dropped connection | Outcome may be unknown. Don't assume no work was done. |
| Tool input or logic error | Usually permanent. Return a sanitised diagnostic to the model when safe. |
| Tool timeout or crash | Side effect may be unknown. Reconcile using idempotency. |
| Internal invariant violation | Fail closed and keep diagnostics. Never ask the model to repair it. |

Errors shown to the model are sanitised. Logs carry full structured context, subject to redaction.

## Retries

Only the transient classes above are retried: rate limits, transient provider errors, and timeouts on calls known to be safe to repeat. Retries use exponential backoff with full jitter, a bounded number of attempts, and a total time cap inside the run's deadline. A `Retry-After` from the provider is honoured when it falls within that cap. When it would run past the retry time cap or the run's deadline, the call fails at once as a provider error (no wait), and the loop or orchestrator decides what happens next. The run ends `deadline_exceeded` only when the deadline has actually passed, so that reason always means time ran out. Each retry is a separate attempt with its own `attempt_id` and its own intent and outcome events; retries inside the model gateway are reported through the application's recorder port ([architecture](architecture.md#components)). There is no automatic fallback: a failed call never moves to another model or provider on its own ([model spec](models.md#routing)). Writes are never retried automatically.

**Built so far:** only the Purdue adapter retries, and it does so inside one recorded attempt. A saved run doesn't show yet how many times the question was sent.

## Budgets

Per run: wall-clock time, model calls, tool calls, tool concurrency, tokens where measurable, clarifying questions, delegation depth, per-tool timeout, external calls, and output size. Accounting is monotonic and correct under concurrency. The model cannot raise its own budget. A tool call is charged when it is proposed, before policy evaluation, so denied calls count; proposed, authorised, and executed calls are counted separately ([ADR 0024](../adr/0024-run-history.md#limits)).

**Defaults.** Until the M1.7 baseline exists, defaults are provisional and generous, and reaching one is logged as a finding. After the baseline, each default is set to about twice the measured p99 for the eval set, and revisited when the workload changes. A budget that real runs never approach catches nothing; one set at the median fails healthy runs.

**Built so far:** `agent ask` stops after 60 seconds, about twice the longest answer in the [baseline](service-objectives.md). Reading the folder can't be interrupted, so there the limit takes effect once reading ends. It doesn't wait for the model to settle, because dropping the connection is all it can do. Evals have no limit for a whole question, so a slow answer is measured instead of cut off.

## Cancellation

A queued or waiting run has nothing in flight and goes straight to `CANCELLED`. A running one enters `CANCELLING`: no new work is dispatched, and cancellation propagates to pending model and tool tasks where the transport allows it. Each in-flight operation is recorded as completed, cancelled, or unknown.

Settling is bounded by a settle timeout, configured per deployment, with a starting default of **30 seconds**, revisited once the M1.7 baseline measures how long cancellation actually takes to settle. When it passes, the run ends `CANCELLED`; every unsettled operation gets an "outcome unknown" marker, and the timeout itself is recorded. Results that arrive later are appended as late outcomes (see [Transitions](#transitions)) and never change the run. Fencing workers off a terminal run comes with leases in M2.1. Uncertain writes are reconciled first, never blindly retried. An internal fault while settling ends the run `FAILED` with `error`; an unresponsive external operation is not an internal fault.

**Built so far:** Ctrl+C cancels an `agent ask` run. There is no settle timeout yet, because dropping the connection is all it can do. If it is pressed while the folder is being read, the run stops once reading ends, or at a second press.

`CANCELLED` means orchestration stopped after a cancellation request. It does not prove that every remote operation stopped or that every external effect was rolled back.

## Orchestration

### Who does what

- **Model / planner:** proposes a decomposition or a sequence of tool calls.
- **Plan validator:** checks structure, operation names, arguments, references, scopes, graph shape, and budgets.
- **Scheduler:** decides which validated nodes are ready and applies concurrency and resource limits.
- **Dispatcher:** runs an authorised operation and returns a normalised result.
- **Run manager:** persists the lifecycle and handles pause, resume, and cancel.

The model is not the scheduler. It never launches tasks, controls concurrency, or bypasses policy.

### Plans are data

A plan node has: a unique ID, a registered operation, validated input (or typed references to upstream results), dependency IDs, risk metadata taken from the registry (never from the model), a timeout within run policy, a retry or failure profile chosen from approved options, and an idempotency key for external side effects.

Validation rejects duplicate IDs, missing or self dependencies, cycles, unknown operations, unauthorised scopes, oversized graphs, and invalid inputs. Values passed between nodes are references to persisted results, never executable expressions.

### Scheduling

**Scope.** M1.2 executes no tools. From M1.8, the tool calls in one model response run through a simple bounded executor (a `TaskGroup` with a concurrency cap set in M1.8), with no plans or dependency graphs. The plan schema, DAG validation, and scheduler below are designed for M4.2, when plan-then-execute is decided.

A node is ready when all its dependencies have succeeded and the run is still active. The scheduler picks ready nodes within global, per-run, and per-tool concurrency limits, resource quotas, deadlines, and the failure policy.

The first scheduler is single-process and in-memory. It persists enough intent and status to be recoverable, or movable to a durable engine, later. It makes no crash-safety claims until M2.1 implements recovery.

Building blocks to study and compose, using as few as the semantics need:

- `asyncio.TaskGroup`: structured concurrency and coordinated cancellation.
- `asyncio.Semaphore`: a concurrency cap. Not a queue, and not fair.
- A bounded `asyncio.Queue` plus a worker pool: backpressure and reusable workers.
- A DAG readiness layer on top of one of the above.

Never call `create_task` without an owner, and never create tasks without a bound.

### Failure policies

Node outcomes: succeeded, failed, timed out, cancelled, skipped, waiting for approval, unknown. Run-level policy is one of:

- **fail-fast:** cancel pending work when a required node fails;
- **continue-independent:** run unaffected branches and skip dependants;
- **collect-errors:** let an aggregation step receive structured failures.

Retries apply only to retry-safe operations, within bounded policy. Compensation is an explicitly defined action per operation, not a generic rollback. Writes are never retried automatically.

### Idempotency

Local orchestration cannot guarantee exactly-once side effects on external systems. Use a stable operation key, persist intent, use the remote system's idempotency support where it exists, and reconcile uncertain outcomes. State the guarantee per tool, not system-wide.

### Subagents (later, on evidence)

A child agent is a child run with: a parent reference, explicitly scoped tools and permissions, its own budgets, isolated context by default (with explicit handoff of selected content), depth and fan-out limits, propagated cancellation, and a result contract. It never inherits the parent's full authority.

### Durability boundary

The scheduler exposes application-level operations: start plan, execute ready node, record outcome, request approval, resume. The durability mechanism chosen in M2.1 implements that port ([ADR 0018](../adr/0018-durable-execution-decided-in-m2.md)). If it is Temporal, workflow code must be deterministic and side effects go in activities. Whatever it is, a step can run again if its outcome wasn't recorded, so tools still need idempotency.

## Testing

Core runtime and scheduler tests use fake model and tool adapters, with no inference server. Required scenarios:

- **Lifecycle:** generated tests for every legal and illegal transition, and stateful invariants ([evaluation spec](evaluation.md#software-correctness-tests)).
- **Runtime:** final answer; tool call followed by final answer; multiple tool calls; malformed arguments; refusal; provider timeout; cancellation; budget exhaustion; approval pause and resume; clarification pause and resume, and the cap; retries stay within attempt and time bounds and honour `Retry-After`; no retry on permanent errors; every completed step leaves exactly one step record.
- **Scheduler:** sequential and parallel DAGs; rejection of cycles, missing dependencies, duplicates, and bad schemas; the concurrency cap is never exceeded; a node never starts before its dependencies; failure propagation follows the policy; cancellation leaves no orphaned tasks; the deadline stops new work; behaviour on duplicate operations is explicit.
