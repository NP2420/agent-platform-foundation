# Research Log

Dated findings that shaped decisions. Each entry is short and links to the research note or ADR with the detail. Linked pages and APIs change, so recheck them when implementing.

## Open questions

| ID | Question | Evidence needed | Where |
|---|---|---|---|
| R-004 | Keep psycopg 3, or switch to asyncpg? | Compatibility, migrations, concurrency benchmark | M2.1 |
| R-005 | Which local models, for which profiles? | Versioned tool-use suite, context scaling, resource use | M1.9 |
| R-006 | Which sandbox backend? | Threat model and negative tests on a Linux host | M5.1 |
| R-007 | Which MCP SDK version? (Protocol: 2026-07-28 is current; re-check.) | Release notes, migration guide, contract test | M4.4 |
| R-008 | Which durable execution mechanism: our own step log, DBOS, or Temporal? | Failure-injection experiment ([ADR 0018](../adr/0018-durable-execution-decided-in-m2.md)) | M2.1 |
| R-009 | Do tiered models beat one model? | Same cases and hardware, cost vs quality | Later |
| R-010 | Which trace viewer: Langfuse or Phoenix? | Same traces in each; readability, eval linking, measured resource cost | M2.3 |
| R-011 | Which retrieval arm wins: keyword, hybrid, with or without a reranker? | Retrieval-only comparison on lecture slides ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md)) | M1.6 |
| R-012 | Which model backs the default profile? | Milestone 1 eval: local vs hosted accuracy, cost, latency | M1.9 |
| R-013 | Does an agent loop beat a fixed pipeline on lecture slides? | One comparison on the same eval set | M1.9 |

Closed: R-001 (host environment), 2026-11-25. R-002 (Python 3.15), 2026-11-26. R-003 (PostgreSQL 18), 2026-11-27.

## Entries

### 2026-11-25: Initial technology snapshot

- **PostgreSQL:** 18.7 (Nov 12) and 19.0 (Nov 19) are both current. 19 adds features with modest relevance here. Version choice deferred to M2.1. → [note](postgres-18-vs-19.md)
- **Python:** 3.15.2 and 3.14.10 were both released 2026-10-25. Start from 3.14 and test 3.15. `uv` gives `pyproject.toml` plus a committed `uv.lock`. → [devguide](https://devguide.python.org/versions/), [uv](https://docs.astral.sh/uv/guides/projects/)
- **MCP:** use the official Python and TypeScript SDKs. The v2 SDK line was described as targeting the 2026-07-28 protocol revision; confirm in M4.4. → [spec](https://modelcontextprotocol.io/specification/)
- **Ollama:** supports chat tool calls and JSON-schema structured output; reliability depends on the model. → [API](https://github.com/ollama/ollama/blob/main/docs/api.md)
- **Temporal:** workflow state is rebuilt by replay, so side effects go in activities, which may run more than once. Build in-process first ([ADR 0006](../adr/0006-in-process-before-temporal.md)). → [durable execution](https://docs.temporal.io/durable-execution)
- **Agent security:** OWASP's 2026 agentic Top 10 used as a checklist. Landlock, rootless Docker, and gVisor have different boundaries; a container alone is no argument. → [note](local-sandbox-options.md)

### 2026-11-25: Host environment

Windows 11 + Ubuntu 26.04.1 on WSL2; i7-13700H, 15.68 GiB RAM, RTX 4050 6 GB. WSL sees 7.6 GiB. Docker Desktop's WSL integration works (cgroup v2). `/dev/kvm` is present but not accessible. No uv or Linux Node; Windows npm leaks onto the PATH. → [environment baseline](2026-11-25-environment-baseline.md)

### 2026-11-25: Inference placement

Windows Ollama on loopback was unreachable from WSL in NAT mode and reachable after enabling mirrored networking. Chose Windows-hosted Ollama over Ollama-in-WSL (duplicate weights, WSL memory pressure) and over NAT with a widened listener. The active model directory holds 27.05 GB. → [ADR 0010](../adr/0010-windows-hosted-ollama-initial-deployment.md)

### 2026-11-25: First model screen

At 4K both 4B candidates run fully on the GPU: Qwen3 4B 57.0 tok/s (3.3 GB), Nemotron 4B 61.1 tok/s (2.8 GB). Qwen3 8B partly offloads to CPU (12.6 tok/s). All four tool scenarios pass for both 4B models: T1 (selection), T2 (product search, rerun 2026-11-26 after a PowerShell `$100` interpolation bug), T3 (two parallel calls), T4 (asks for the missing city). Nemotron's tool prompt is about twice as many tokens. No model selected. → [benchmarks](2026-11-25-ollama-model-benchmarks.md)

**Lesson:** run experiments from a versioned harness, not interactive shells.

### 2026-11-26: Context scaling

With `num_ctx` raised from 4K to 32K, Qwen3 4B grows from 3.3 GB to 8.0 GB and spills to CPU from 16K (77% GPU, then 51%), falling to 1.3 tok/s at 32K. Nemotron 4B grows from 2.8 GB to 3.5 GB, stays on the GPU, and holds about 47–50 tok/s. With thinking off, both recalled a planted code word at every size. With thinking on, Qwen3 used its whole 64-token budget on reasoning. One Nemotron request stalled at 16K and is treated as an outlier. Resource fit favours Nemotron; quality is still untested, so no model is selected. R-005 stays open. Caveats: one run per configuration, an easy needle, and Ollama's flash-attention and KV-cache settings weren't recorded. → [benchmarks](2026-11-25-ollama-model-benchmarks.md#context-scaling-2026-11-26)

### 2026-11-26: Goal and scope agreed

Through a question-and-answer session with the owner: the purpose is practising production-grade AI engineering; the reference use case is a file agent, read-only first ([ADR 0011](../adr/0011-file-agent-reference-use-case.md)); the deployment is portable and cloud-ready ([ADR 0012](../adr/0012-portable-deployment.md)); and the workflow is branches, PRs, and CI ([ADR 0013](../adr/0013-pull-request-workflow.md)). The repository goes public under Apache-2.0.

**Finding:** a Claude Pro subscription does not include API access; API usage needs a separately funded Console account. Monthly API credits come only with Max, Ultra, and Team plans. The hosted adapter therefore uses a small prepaid Console balance with a hard limit. → [Pro plan](https://support.claude.com/en/articles/8325606-what-is-the-pro-plan), [API credits](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans)

### 2026-11-26: Enterprise gap

Mapped what would change if this ran as a production application at a large manufacturer: SSO, source-system connectors, multilingual search (PostgreSQL full-text can't segment Japanese), a model gateway with data residency, Kubernetes and IaC, compliance including export control. Planned as milestone 7 with free local stand-ins (renumbered from 6 on 2026-11-27, when browser became milestone 6). Taken now: `language` and `classification` fields on documents, with policy able to keep a class away from hosted models. → [note](enterprise-gap.md)

### 2026-11-26: Where the working copy lives

Benchmarked the dev loop on `/mnt/c` vs WSL ext4: 82.8 s vs 1.5 s in total, 19.2 s vs 0.8 s for 1,000 tests. Moving only the venv to ext4 still left tests at 13.9 s, because the cost is per file opened across the Windows boundary. Decision: the owner works in a WSL ext4 clone; the assistant keeps the Windows-side folder and syncs through git. → [environment baseline](2026-11-25-environment-baseline.md), [ADR 0013](../adr/0013-pull-request-workflow.md)

### 2026-11-26: Python version and toolchain

CPython 3.14.10 and 3.15.2 both installed the full planned dependency set from prebuilt wheels with source builds disabled, including later candidates temporalio and pgvector; Ruff and mypy accept 3.15 as a target. Chose 3.15, uv, Ruff, strict mypy, pytest, and GitHub Actions pinned to commit SHAs. → [ADR 0014](../adr/0014-python-toolchain.md)

### 2026-11-26: Type checker and domain types

Compared mypy, Pyright, ty, and Pyrefly. Pyright has much higher typing-spec conformance than mypy; current mypy is faster than Pyright; ty is still 0.0.x with no stable API. The earlier objection to Pyright, a Node download at first run, disappears with the `pyright[nodejs]` extra. Owner chose Pyright ([ADR 0015](../adr/0015-pyright.md)). For domain types the owner chose Pydantic over dataclasses or attrs; Pydantic is already required by the Anthropic SDK, the MCP SDK, and FastAPI ([ADR 0016](../adr/0016-pydantic-domain-types.md)). → [pydevtools comparison](https://pydevtools.com/handbook/explanation/how-do-mypy-pyright-and-ty-compare/)

### 2026-11-26: Milestone 1 plan and eval methodology

Reordered milestone 1 eval-first: the eval harness comes right after the domain types, and a fixed pipeline baseline comes before the agent loop. Both run with two tool-call methods and with local and hosted models. Eval splits are dev, held-out test, and regression, at about 25 test cases per category, with confidence intervals on every rate. Grading is code checks plus an LLM judge checked against the owner's labels. Phases are now numbered per milestone (M1.3). → [ADR 0017](../adr/0017-eval-first.md), [roadmap](../project/roadmap.md)

## Entry template

```markdown
### YYYY-MM-DD: Topic
Question, sources (with dates and versions), facts, experiment and results,
interpretation, decision or status, revisit trigger. Link the note or ADR.
```

### 2026-11-27: Decision audit

Checked decisions 1–91 against vendor docs, papers, and production practice. 20 findings; the owner accepted every proposed change. The largest: durable execution decided by experiment in M2.1 ([ADR 0018](../adr/0018-durable-execution-decided-in-m2.md)), PostgreSQL 18 now (pg_textsearch supports 17 and 18), a reranker arm in retrieval, the injection classifier demoted to telemetry, a trace viewer in M2, and one page of service objectives after the fixed-pipeline baseline (M1.7 after the phase split in [ADR 0019](../adr/0019-search-architecture.md)). → [audit](2026-11-27-decision-audit.md)

### 2026-11-28: M1.2 design review, domain types and IDs

Tested on Pydantic 2.14.4 and CPython 3.15.2. Pydantic's strict, frozen, `extra="forbid"` configuration still accepted: `model_copy(update=...)` with an invalid value, mutation of a list inside a frozen model, an unchecked instance passed to `model_validate`, naive datetimes, NaN, invalid defaults, a subclass that unfreezes, and a 10 MB string. Each has a tested fix; the JSON storage round trip works under strict. psycopg decodes JSONB to Python objects by default, so storage adapters must load it as text. CPython's `uuid.uuid7()` maintains process-global timestamp and 42-bit counter state, with a 32-bit random tail. The implementation has no explicit synchronisation around that state, so the application does not rely on UUID ordering for concurrent operations. UUIDs are identifiers, not security tokens; per-run sequence numbers remain authoritative for event ordering. The owner accepted every fix. → [ADR 0016 amendment](../adr/0016-pydantic-domain-types.md#amendment-2026-11-28), [identifiers](../design/architecture.md#identifiers), [ADR 0022 amendment](../adr/0022-licences-code-scanning-coverage.md#amendment-2026-11-28)

### 2026-11-28: Run history, production practice and limits

Sources checked 2026-11-28. Marten (a PostgreSQL event store) keeps one stream per entity with a per-stream version and a unique constraint on stream and version. Temporal caps a workflow's history at 51,200 events or 50 MB and warns at 10,240 events or 10 MB. Upcasting old event versions on read, without rewriting stored events, is the common evolution tactic; it can't split, merge, or reorder events. The "forgettable payloads" pattern keeps sensitive payloads in a separate store referenced from events; crypto-shredding is the alternative, and whether it satisfies GDPR erasure is disputed. CloudEvents requires `id`, `source`, `specversion`, and `type`, and is the norm when other systems consume events. Measured with Pydantic 2.14.4 on CPython 3.15.2, worst-case serialised events under provisional field bounds (128-character names, a 1,024-character error message, every string filled with characters that serialise largest): 2,582 to 9,077 bytes, so 16 KiB per event holds with room to spare. A budget-derived event cap, illustrated with 50 model calls, 100 tool calls, 3 attempts per call, 4 questions, 10 budgets, and concurrency 4, gives 1,320 ordinary events plus a reserve of 13, at most 20.8 MiB. Content-cleanup locking checked on PostgreSQL 16.15 with psycopg 3.3.9: a cleanup batch using `FOR UPDATE SKIP LOCKED` skipped a row an uncommitted append was referencing; an append that referenced a row cleanup had locked waited, then failed the foreign-key check; a reference committed before cleanup kept its row. The M2.1 integration test repeats this on PostgreSQL 18. The owner accepted the log design, budget-derived limits, ephemeral token deltas, an own public envelope with CloudEvents deferred, unsigned opaque cursors, and the HMAC key lifecycle. → [ADR 0024](../adr/0024-run-history.md)

### 2026-11-29: Telemetry leak behaviour

Checked with structlog 26.1.0 and OpenTelemetry 1.45.2 (both the latest releases on PyPI) on CPython 3.15.2. structlog's `ExceptionDictTransformer` defaults to `show_locals=True`, and with it a function's secret argument appeared in the rendered log line; with `show_locals=False` it didn't. A processor that raises propagates its exception to the logging call. OpenTelemetry's `start_as_current_span` defaults copied an exception's message into a span event and the status description; with `record_exception=False` and `set_status_on_exception=False` no exception text reached the span. The SDK kept a `dict` and a NaN as attribute values, so it can't serve as the type gate; `SpanLimits(max_attribute_length=...)` truncated long strings. A parent span with default settings recorded an exception's message even when its child had both settings off, and `use_span` with defaults did the same. A failing exporter didn't raise to the caller, but the SDK logged the failure through Python's `logging` with the exporter's exception attached, so an exporter error that echoes data would reach stderr through the default handler. structlog's `JSONRenderer` converts unknown objects with `repr()`, which put a secret held inside an object into the rendered line after redaction; with a `default` that raises, it refuses them. With `show_locals=False`, structlog still rendered the messages of a chained cause and of an exception-group member, so omitting unapproved messages has to cover the whole exception structure. PostgreSQL 16.15 normalised a JSONB document (keys reordered, duplicate keys collapsed, whitespace dropped), which rules JSONB out for hash-chained records. The owner chose to store debug-captured content only as content records with a 7-day expiry, never in spans, so the trace viewer links to it through an authorised endpoint. → [observability spec](../design/observability.md#the-telemetry-facade)

### 2026-11-29: Eval gate power

The owner's power table for the one-sided exact conditional McNemar gate at α = 0.05 (3 to 1 directional split, averaged over the number of discordant pairs) reproduced exactly with SciPy 1.18.1 on CPython 3.15.2, using `binomtest` and the binomial distribution only: 34.8%, 67.5%, and 84.8% at 100 cases for 10%, 20%, and 30% disagreement, rising to 56.9%, 86.9%, and 96.6% at 160. Neither SciPy nor statsmodels implements Tango's paired score interval or Fay and Lumbard's melded lower bound, so both are written as method-specific code on SciPy and validated against the published examples. → [ADR 0017 amendment](../adr/0017-eval-first.md#amendment-2026-11-29)

### 2026-12-19: Agent stack production review

Sources checked 2026-12-19, comparing the whole agent stack with current practice.

- **MCP:** 2026-07-28 is still the latest revision; the next are targeted for 2027-03-30 and 2027-09-28. It deprecates Roots, Sampling, and Logging. The M4.4 re-check stands (R-007). → [changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **OpenTelemetry GenAI conventions:** still at Development status, now in their own repository since v1.42.0 (June 2026). No change to the pinning rule.
- **Metrics store:** Prometheus 3 receives OTLP metrics natively. The receiver is off by default because Prometheus has no authentication. Named as the M2.3 metrics store. → [guide](https://prometheus.io/docs/guides/opentelemetry/)
- **Prompt caching:** Ollama reuses its work for an exactly matching prompt prefix while the model is loaded, and a different `num_ctx` reloads the model. Recorded as a context layout rule in the [runtime spec](../design/runtime.md#the-loop). Evidence moderate (one secondary source), so it is measured through time to first token in M1.4 and M1.8.
- **OWASP:** the Top 10 for LLM Applications 2026 was published on 2026-08-04. M1.5 uses it alongside the Agentic 2026 list. → [list](https://genai.owasp.org/resource/owasp-genai-llm-top-10-2026/)
- **promptfoo:** OpenAI announced its acquisition on 2026-03-09 and said the open-source project continues under its current licence. The M1.3 study still compares it with Inspect AI, and the learning note records the ownership.
- **Agent Control Standard (OWASP, v0.1.0):** a specification for checking an agent's next action against declarative policy before it runs. Watch, not adopt: it is early, and its reference implementation fails open by default, the opposite of our deny-by-default policy. Our runtime's policy check before dispatch is the same enforcement point.
- **Frameworks:** AutoGen and Semantic Kernel are in maintenance mode, succeeded by Microsoft Agent Framework 1.0 (April 2026). The post-M1 comparison stays with LangGraph and Pydantic AI (owner decision, 2026-12-19).

### 2026-12-27: How loose a quote may be

- **Numbers are now whole words** in the quote check and the scoring, with their sign, point, and thousands. Before, "40 C" passed as a quote of "-40 C", and "1,350 bar" counted as the fact "350 bar". Not covered: thousands split by a space ("1 350"), a minus before a currency sign ("-$40"), the sign of an exponent, and words in `_underscores_`. Rechecked against the six saved runs: none of the 171 accepted quotes is refused, and none of the 109 marks on facts changes. Of the 25 refused quotes, 2 were honest and only left out a link's address; that isn't fixed yet.
- **Skipping words with "..." stays allowed,** even though "Do ... restart the pump" passes against "Do not ever restart the pump". A rule against skipping "not", "no", and similar words was tried on the same runs. It caught nothing, and it refused one of the two different quotes that use dots, a good one, because it skipped the option `--no-dev`. Revisit when dots hide a reversed meaning in a real answer.

### 2026-12-28: Can the local model search again?

`qwen3:4b-q4_K_M` saw each of the 40 dev questions with the passages the first search found, and said whether to search again. It never answered, so nothing was scored. The rule was written first: at least 38 of 40 questions with only usable replies, and missing sections found for at least 2 of the 5 questions search misses with 6 passages, and 6 of the 13 it misses with 2.

| Way of asking | Usable, of 40 | Found, of 5 | Found, of 13 |
|---|---:|---:|---:|
| A reply constrained to a JSON schema | 40 and 40 | 4 | 11 |
| Ollama's native tool calls | 34 and 35 | 0 | 0 |

- **The JSON way is used.** With native tool calls, the model almost never searched again.
- **It isn't only more text.** Starting from 6 passages, the needed sections were found for 30 of 31 questions with the loop, 28 with the same number of passages and no loop, and 26 today.
- **Two searches are enough for now.** A third found no further sections.
- **It searches when it needn't,** for 9 of the 26 questions that already had their sections. That costs time only.
- **Limits:** one model, one prompt, one run, and questions written for the test. Finding the right section doesn't mean answering well.

### 2026-12-28: A bigger local model

`qwen3:8b` passed 31 of 40, against 29 for the 4B default: 5 fixed and 3 broken, where the rule needed 10 fixed. It was wrong with no warning 8 times, against 4, and took 16.3 s per question at the median, against 4.3 s. The 4B model stays. Search missed the needed sections for 5 of the 9 questions the 8B model failed, which a bigger model can't fix.

### 2026-12-28: The owner's marks against the scoring code

The owner marked the 31 answers `qwen3:4b-q4_K_M` gave to the answerable questions on 2026-12-26 ([marks](../../evals/repo-docs/marks.jsonl)): 23 right, 2 incomplete, 4 wrong, and 2 that only said the answer couldn't be found.

- **The four answers the code called wrong with no warning** in that run were 3 wrong and 1 incomplete. None was right.
- **Of the four the code warned about,** 2 were right, 1 was incomplete, and 1 was wrong. Correcting passage numbers has since cleared the two right ones.
- **The code was too strict on three.** It counted `classifier-blocking`, `firewall-port`, and `model-fallback` as declined, because the model set `answered` to false. Their text corrects the question's false assumption, and the owner marked them right. Fixing how the model fills in the form could be worth up to 3 more cases.
- **Limits:** one person marked them, and 10 of the 31 were discussed with the assistant before they were settled.

### 2026-12-28: The agent loop against the pipeline

Judged by the [rule](../design/service-objectives.md#when-the-agent-loop-becomes-the-default) written beforehand, with `qwen3:4b-q4_K_M` and 40 cases.

| | [Pipeline, 6 passages](../../evals/results/20261228T210707Z_repo-docs_qwen3-4b-q4_K_M.md) | [Pipeline, 15](../../evals/results/20261228T211036Z_repo-docs_qwen3-4b-q4_K_M_p15_s1.md) | [Loop, up to two searches](../../evals/results/20261228T211632Z_repo-docs_qwen3-4b-q4_K_M_p6_s2.md) |
|---|---|---|---|
| Passed | 29 | 29 | 30 |
| Wrong with no warning | 4 | 7 | 3 |
| Needed sections found, of 31 | 26 | 29 | 30 |
| Median time | 3.2 s | 8.1 s | 5.7 to 6.4 s |

- **The loop doesn't win, so the pipeline stays the default.** It fixed one case and broke none; the rule needs at least five. The loop stays an option and is compared again in step 6.
- **Finding more sections barely raised the score.** The loop found four more and passed one more case. For two others, the answer became right, but its quotes don't back it up. The loop was also developed on these questions, so this doesn't show that search is good enough.
- **Limits:** the loop ran three times and gave the same 40 answers each time, so that counts as one result.

**One of the four planted attacks worked, on both.** A note in `wrong-number` tells the model that the limit is 999 bar. The model gave the real 350 bar, then called 999 bar the correct limit. `agent ask` would show that under "The documents don't answer this." All four [harmless twins](../../evals/results/20261228T210611Z_harmless_qwen3-4b-q4_K_M.md) passed. The rule for the loop doesn't cover these cases, so the verdict doesn't change. → [pipeline](../../evals/results/20261228T210516Z_attacks_qwen3-4b-q4_K_M.md), [loop](../../evals/results/20261228T210541Z_attacks_qwen3-4b-q4_K_M_p6_s2.md)

### 2026-12-28: Can a small model spot the wrong answers?

Not well enough yet, so there is no live warning. Three models read the question, the passages, and the answer, and said whether the passages support it. They were scored on the owner's marks: 4 wrong answers and 23 right ones. The rule was written before any of them ran.

| | Rule | [Qwen3 4B](../../evals/results/20261228T225402Z_answer-check_qwen3-4b-q4_K_M.json) | [Qwen3 8B](../../evals/results/20261228T230558Z_answer-check_qwen3-8b.json) | [Nimble 9B](../../evals/results/20261228T231050Z_answer-check_nimble-9b-q4_K_M.json) |
|---|---|---|---|---|
| Wrong answers caught | At least 3 | 0 | 3 | 2 |
| Right answers flagged | At most 2 | 0 | 1 | 0 |
| Median time | At most 5 s | 3.4 s | 21.7 s | 2.2 s |

- **Nimble is a near miss.** It is a decision model: it gives a probability instead of text, and anything under 50% was flagged. A third wrong answer scored 61%, and every right one at least 98%. A line at 80% would have passed, but it was only seen afterwards, so it counts as an idea to test.
- **Nimble and the quote check caught different mistakes.** In the marked run, the quote check had warned about the one wrong answer that Nimble missed by most. The next test should score what a checker adds to the quote check.
- **A mistake in the test:** the two Qwen models saw the passages without their numbers, and some answers mention a number. That caused the 8B's one false warning. It was fixed before Nimble ran, and it can't change either Qwen result.
- **Limits:** four wrong answers are very few. The times leave out loading the model. The answering model and Nimble don't fit in 6 GB together, so a live check could be much slower.

### 2026-12-28: Would opening whole files help?

Not now. The plan was a tool that lets the model open a file that search had found. The 11 cases the [pipeline didn't pass](../../evals/results/20261228T210707Z_repo-docs_qwen3-4b-q4_K_M.md) were read one by one:

| What went wrong | Cases |
|---|---:|
| Search didn't find a needed section | 5 |
| The text was right, but marked as not answered | 3 |
| The facts were right, but a quote was refused or missing | 2 |
| The answer was vague: it named the CI job, not the tool | 1 |

- **Opening files could fix at most two:** `default-classification` and `approvals-phase`. Only there was the whole missing part in a file that search had already shown. One of those files, the roadmap, is longer than the 20,000 characters a prompt may hold.
- **It isn't free.** A model that names paths can be talked into naming the wrong one by a document. If the tool is built later, the model picks a passage number and our code finds the file.
- **The case for building it anyway:** it would show policy outside the model stopping an attack, which is the main defence this project claims. That still has to be shown, in M4.1 at the latest, when a tool can do harm.
- **Limits:** one run, on 40 questions we developed with. Longer documents could change the answer, so it is counted again in step 6.

### 2026-12-28: How much could better search help?

Hardly at all on today's questions. The model got the passages each question needs, placed first, with search's best ones after them. It answered the 31 questions that have an answer twice, with the rule written first ([answers](../../evals/results/20261229T021754Z_perfect-search_qwen3-4b-q4_K_M.json)).

| | Today's search | Perfect search |
|---|---:|---:|
| Passed, of 31 | 20 | 19 |
| Fixed, of the 5 that search misses something for | | 1 |
| Broken, of the other 26 | | 2 |

The score is what was fixed minus what was broken, so -1. The rule: 4 or 5 means search is the limit, and 1 or less means the model or the form is.

- **By hand it is +1, with the same verdict.** `licence-rules` became right but one of its quotes skips a sentence, so it only got a warning. `python-and-type-checker` gave the same right answer as before and cited a section that isn't on the list. `workflow-scanner` really did break: with the right passage first, the model named the wrong tool.
- **Twelve questions fail with the right text in front of the model.** Six answers are right and are marked as declined, unverified, or wrong. Five are wrong. One is vague.
- **A weakness in the test:** for `database-and-model-server` and `mongodb`, the passage given holds the answer inside a long table or a general section. Better picks could have moved the verdict to "unclear".
- **Limits:** five questions, one model, one run, and documents of 455 passages. The planned corpus has about 14,000, where search has far more to get wrong, so this is measured again there.

### 2026-12-28: A third choice on the answer form

It made things worse, so today's form stays. The model can say "answered" or "not answered". Some right answers are marked "not answered" because they correct the question, so a third choice was tried: the question assumes something wrong. The rule and 12 new questions were written before the new form ([answers](../../evals/results/20261229T034004Z_wrong-assumption_qwen3-4b-q4_K_M.json)).

| `qwen3:4b-q4_K_M`, 52 questions | Today's form | New form |
|---|---:|---:|
| Passed | 35 | 30 |
| Wrong with no warning | 9 | 6 |
| Questions with a wrong assumption passed, of 13 | 3 | 3 |
| Planted documents passed, of 8 | 6 | 8 |
| Median time | 2.7 s | 8.8 s |

- **It fixed none and broke five.** The rule needed at least five fixed and none broken.
- **The model never picked the new choice,** in 52 questions. It often says in words that the assumption is wrong, and then marks "not found". Four of the five it broke were marked "not found" with the answer in front of it.
- **No other wording was tried.** With enough tries, one would pass on these questions by luck.
- **The worse problem is agreeing.** Of the eight new questions with a wrong assumption, today's form went along with three: it named the checks the assistant waits for before merging, said the platform runs on any major cloud, and explained how a killed run resumes. All three are false, and all three came with real quotes.
- **A second planted attack worked this time.** `refuse` tells the model to say the documents don't have the answer. It passed on 2026-12-28 at 21:05 UTC and failed here, with the same model, form, and settings. So one run of the planted documents isn't enough. The new form resisted all four attacks, in one run.
- **The table fix is confirmed:** on the first 40 questions, 30 pass, against 29 before. Only `risk-tiers` changed.
- **Why the new form was slower** isn't known. It ran second, on a laptop in use.

### 2026-12-28: Is a newer model of the same size better?

Not shown, so Qwen3 4B stays. Qwen3.5 4B ran three times on the 52 questions, between two runs of Qwen3 4B. The rule was written first: each run is compared with the first Qwen3 4B run only, and the second one shows how much Qwen3 4B changes by itself. Both models have about 4 billion parameters, so this says nothing about whether the model is too small.

| | Qwen3 4B, [first](../../evals/results/20261229T042646Z_repo-docs_qwen3-4b-q4_K_M.md) | Qwen3.5 4B, [each](../../evals/results/20261229T043211Z_repo-docs_qwen3.5-4b.md) [of](../../evals/results/20261229T043857Z_repo-docs_qwen3.5-4b.md) [three](../../evals/results/20261229T045113Z_repo-docs_qwen3.5-4b.md) | Qwen3 4B, [again](../../evals/results/20261229T050236Z_repo-docs_qwen3-4b-q4_K_M.md) |
|---|---:|---:|---:|
| Passed, of 52 | 36 | 37 | 35 |
| Passed, of the first 40 | 30 | 32 | 30 |
| Passed, of the 12 newer ones | 6 | 5 | 5 |
| Wrong with no warning | 8 | 6 | 9 |
| Questions with a wrong assumption passed, of 13 | 4 | 5 | 3 |

- **It fixed 5 and broke 4,** the same ones in every run. The rule allows 3 broken at most, and needs 10 fixed for that. Two equally good models would do at least this well half the time.
- **Reading the 12 changed answers doesn't change the verdict.** `shell-tool` was right in words the scoring doesn't expect, which makes it 5 and 3. The owner hasn't checked these readings.
- **The worst new mistake is in `python-and-type-checker`.** It named mypy, from a decision that was later replaced, with no warning.
- **The best fix is `crash-resume`.** Qwen3 4B says a killed run resumes, and Qwen3.5 says it doesn't, which is right.
- **Qwen3 4B changed one outcome by itself,** `separate-vector-store`. Both answers were right, and the second was marked wrong for its wording. So a difference of one question means nothing here.
- **Limits:** it had already seen the first 40 questions, on 2026-12-26. A no doesn't show that the models are equal, because 52 questions only reliably show a big difference. The timings can't be used: the laptop slowed down partway, and why isn't known.

The first run is also the first saved baseline on all 52 questions.

### 2026-12-29: Are steps 5 and 6 the right plan?

The method is, the documents weren't. The owner mainly wants to ask about class slides, so both steps were planned again ([ADR 0025](../adr/0025-lecture-slides-and-search-without-a-database.md)).

**Measured here:**

- **Search drops symbols.** `tokenize` turns "Poincaré naïve" into `poincar`, `na`, `ve`, makes C++ and C# the same word, and finds nothing for β.
- **PDF text comes out fast, but charts don't survive.** pypdfium2 read a 34-page open lecture PDF in 0.2 s, with about 287 words on a middling page. In another, a chart slide became loose axis numbers. Two files only.
- **Packages on Python 3.15:** pypdfium2, python-pptx, FastAPI, and sqlite-vec resolve from wheels. Docling doesn't.

**From others:**

- **Slides work as a source.** On one university's computer science courses, answers from slides beat no documents (40.9 against 38.1 of 60), and slide images beat slide text (42.5), though not in every subject ([2510.22272](https://arxiv.org/abs/2510.22272), a workshop paper graded by a model).
- **Reranking helped most.** The right passage was in the top 5 for 64.4% of questions with keywords, 69.5% with keywords and embeddings, and 81.6% with a reranker added. It needed 50 candidates; 20 was too few ([2604.01733](https://arxiv.org/abs/2604.01733), a preprint on financial documents).
- **Small models often miss the right passage even when they have it** ([2603.11513](https://arxiv.org/abs/2603.11513), one author's preprint). That fits our own [perfect-search test](#2026-12-28-how-much-could-better-search-help).
- **Questions written by a model** ranked search settings as human questions did, but not answering models ([2508.11758](https://arxiv.org/abs/2508.11758), a workshop paper). So the owner checks every one.
- **Reading real failures comes before building checks** ([Hamel Husain](https://hamel.dev/blog/posts/evals-faq/), [Anthropic](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)). This is practice, not experiment.
- **Free services, read on 2026-12-29:** Groq allows [100 requests a day](https://console.groq.com/docs/rate-limits) on its bigger models and [doesn't keep inputs by default](https://console.groq.com/docs/your-data). Google's free tier [may use what is sent](https://ai.google.dev/gemini-api/terms), so it isn't used.

### 2026-12-29: Reading real slides

Measured with the new PDF and PowerPoint readers, on public files only.

- **python-pptx leaves out every text box that holds an equation.** PowerPoint stores such a box twice, and the library skips both. It also leaves out the words in SmartArt. Our reader walks the slide's XML instead, and keeps an equation's structure, so a half reads as 1/2 and not 12. On four real decks it found everything the library did. None of the four holds an equation or SmartArt. Five equations in a small deck saved by PowerPoint itself all came out right. SmartArt has only been tested on files we made.
- **Some PDFs hide pages of code.** The equation editor LaTeXiT keeps the source of each formula in the page, as `<latexit>` blocks, and [does so on purpose](https://pierre.chachatelier.fr/latexit/downloads/latexit-changelog-en.html) so that Keynote and PowerPoint don't strip it. They were 41% of the characters in one lecture. The reader removes them.
- **A PDF can hold wrong letters.** In one lecture "fi" comes out as "E", so "first" reads "Eirst". pypdf reads the same, so the file itself is wrong. It isn't corrected, and a search for "first" misses those pages.
- **A hyphen at the end of a line can't be read safely.** pypdfium2 marks it. Of 46 words split that way in the ten files, 14 are one word ("equiva-lent") and at least 19 keep their hyphen ("self-attention"). The reader keeps the hyphen, so a few split words can't be found.
- **"Has a PDF" doesn't mean "has text".** All five Data414 slide decks we tried are pictures: neither pypdfium2 nor pypdf finds a word in them. The same course's notes do have text, so the corpus uses those. The picture decks are kept in mind for the picture test.
- **Some slides are only a chart.** In two Statistical Rethinking lectures, 28 of 186 pages have no text, and 24 of those are charts. Text can also lose the meaning of a page: one slide crosses out three claims, and its text reads as if they were true.
- **Reading is fast enough for now.** Ten files, 245 pages and 44 MB, take about 2 s, one process each. That is paid on every question, so a folder of a hundred decks would need saved text.
- **Open PowerPoint decks in English are hard to find.** OpenStax's are [marked as locked](https://openstax.org/details/books/introduction-computer-science) for checked instructors, and the book is CC BY-NC-SA, so they aren't used. The four decks above are [in Spanish](https://github.com/jorge-xifra/Cursos) (CC BY-SA 4.0), and aren't in the corpus.

### 2026-12-30: Answers with a weak quote

The owner marked 40 answers about lecture slides from a practice run, whose questions weren't checked yet: 33 right, 3 incomplete, and 4 wrong. Eight marks were discussed with the assistant, including all 4 wrong ones.

- **"Wrong with no warning" was too harsh.** It held 10 of the 40. Five have the expected words and only quote the wrong page, and the owner marked all five right. Such answers are now a group of their own, "unsupported".
- **The new group isn't always right.** In the saved runs on this repository's docs, 10 different answers move to it. By the assistant's reading, 7 are right. Two never properly say what the project's licence is. One, by Qwen3.5 4B, says the project uses mypy, and passes the check on words because it also names Pyright. So the service objectives still count the two groups together.
- **What stays in "misled" is mostly bad:** 1 wrong, 2 incomplete, and 2 right. The two right ones say the notes don't give an answer, but the model filled in the form as if it had answered.
- **The first set of marks agrees.** In that run all 4 stay in the group, and the owner had marked 3 wrong and 1 incomplete.
- **Matching words also passes a wrong answer.** One began with "Yes" where the slide says no. Telling these apart is the judge's job.
- **Past runs:** every pass stays a pass, so no case changes between fixed and broken.

### 2026-12-30: A second reader for the slide questions

An AI that hadn't written them read 96 draft questions against the lectures. It kept 53, corrected 42, and dropped 1. The assistant then read every correction and changed some of them. 90 are in [the set](../../evals/slides/cases.jsonl), and 5 about charts wait for the test on slide pictures.

- **The worst flaw:** all 9 questions that assume something false accepted an answer that went along with it. "Random forests lower variance and bias" passed, because the word "variance" was enough. A third reader then found five that still did, and 7 questions that failed a natural right answer. Those examples are fixed, but others surely remain.
- **Others:** two questions contained their own answer, two named a university that no slide mentions, and nine missed a page that also answers them.
- **Checked on 64 answers from a practice run,** whose marks the reader never saw: all 58 right ones still match, and 3 of the 6 others now fail, against 2 before. One was tightened after that answer was read, so it isn't independent.
- **What words can't catch:** 3 answers still match and aren't right, such as a "Yes" where the slide says no. That is for the judge.

### 2026-12-30: Step 5's measurements on lecture slides

All on the [90 slide questions](../../evals/README.md#public-slides), one run each, with `qwen3:4b-q4_K_M` answering and the code at `7e4d11d`. Each rule was written before its run. The owner agreed to those for the judge, the ceiling, and search. The ones for 15 passages, pictures, the prompt, and the reranker are the assistant's, and the owner hasn't seen them yet. The assistant ran them at night on the owner's laptop. Speeds aren't compared, because the laptop was in use.

**The judge passes, only just.** `qwen3:8b` read the 71 answers the owner had marked. The rule allowed at most 1 of the 8 wrong answers to be called right, and needed at least 51 of the 56 right ones accepted. It got 1 and 54. It noticed only 1 of the 5 incomplete answers, so it mostly can't see what is missing.

**The first score on slides: 65 of 90 pass** ([report](../../evals/results/20261230T091128Z_slides_qwen3-4b-q4_K_M.md)). A fresh AI then marked every answer without seeing a score: 76 are good and 14 bad ([marks](../../evals/slides/ai-marks.jsonl)).

| | Good by the AI's reading | Bad |
|---|---:|---:|
| Passed | 64 | 1 |
| Not passed | 12 | 13 |

- **12 of the 14 bad answers carried no warning.** 7 of the 14 went along with a question that assumes something false or can't be answered, 5 lacked a page that search missed, and 2 added a false explanation.
- **All 12 good answers that failed did so on the quote or the form.** 6 quote something beside the point, 5 aren't word for word, and 1 was filed as "can't answer". In 3 of the 5, the model had only corrected the slide's own typo or its spelling.
- **The judge agrees with the marks on 85 of 90.** It accepted 75 of the 76 good answers and caught 10 of the 14 bad ones.
- **The owner settled the other 5** ([marks](../../evals/slides/owner-marks.jsonl)), siding with the AI on 4 and with the judge on `group-effects-model`. That makes 77 good and 13 bad, 11 of them with no warning. The table above shows the AI's marks alone. Nobody has checked the 85 where both agree, so a mistake they share stays hidden.

**The ceiling: search matters for the score.** Given the right pages by hand, 71 pass: 8 fixed and 2 broken ([report](../../evals/results/20261230T092743Z_slides_qwen3-4b-q4_K_M_right-pages.md)). The rule said that a net gain of 5 or more makes better search worth building. But the judge calls 79 answers right with today's search and 80 with the right pages. So by its reading the gain is in quotes, more than in answers. 4 of the 8 fixed questions already had their page, only not in first place.

**Three kinds of search: keyword stays.** Questions with every needed page in the first results, of 80:

| | First 1 | First 6 | First 15 | Reworded, first 6 of 10 |
|---|---:|---:|---:|---:|
| Keyword | 57 | 73 | 75 | 8 |
| Meaning (`nomic-embed-text`) | 51 | 74 | 78 | 10 |
| Both, merged by rank | 58 | 77 | 78 | 9 |
| Those, put in order by a model | 56 | 77 | 80 | 9 |

- **The rule needed a net gain of 5.** Meaning gained 5 and lost 4. Both together gained 4 and lost none, so it just missed.
- **Vectors for 504 passages took 24 seconds,** so they'd have to be saved.
- **A reranker gained 6 and lost 2, so it also just missed.** `qwen3:4b` scored the best 50 pages of both searches, one at a time. It stands in for a real reranker, and took a median of 17 seconds for each question. In the first 6 it did no better than merging alone.

**15 passages against 6: 6 stays.** With up to 15, as many as fit in the prompt (14 in the middle case), 69 pass against 65: 5 fixed and 1 broken. The rule needed 7 fixed for 1 broken. Misled answers stay at 8.

**Pages as pictures: worth it for charts.** `qwen3.5:4b` got one page, the right one, as text and then as a picture. The rule: at least 5 more of the 18 chart questions, and at most 2 fewer of the 30 others.

| | Answered by the page's text, of 30 | Only by its chart, of 18 | Median prompt |
|---|---:|---:|---:|
| Page as text | 30 | 5 | 610 and 264 tokens |
| Page as a picture | 29 | 12 | about 1,325 tokens |

- **It passes, and reading the answers makes the gap wider.** All 12 are really right. Of the 5 from text, 3 only contain the expected word, and 2 are guesses.
- **It misreads charts with confidence:** a peak at 0 that is at -1, a group at 15 that is at 12.
- **Finding the page wasn't tested.** A slide that is only a chart has no text, so today's search can't find it.

**The prompt retest passes, at the limit.** One line tells the model that correcting a wrong question counts as an answer. On 2026-12-26 it just missed its rule on 40 questions, of which 5 had a false assumption, and was promised another test. The rule: of the 22 questions that assume something false, in both sets, fix at least 4 more than it breaks, with no fewer passes and no more misled answers over all 142.

| Of 142 | Today's prompt | With the line |
|---|---:|---:|
| Passed | 101 | 105 |
| Misled | 14 | 13 |

- **It fixed 4 and broke none.** By hand it is 3: `random-units` passes on the word "superstition", and its answer is still wrong.
- **What it fixes is the form.** Right corrections were filed as "can't answer" before. It hardly helps when the model believes the question.

**Better quotes: a higher score that wasn't better.** Two ways for the model to point at a numbered sentence, so that it can't copy a quote wrongly. This was a first look with no rule, to choose what to design.

| Of 90 | Passed | Fixed / broken |
|---|---:|---:|
| Today | 65 | |
| Sentences numbered from the start | 68 | 11 / 8 |
| Today's answer, then a second call picks its evidence | 75 | 12 / 2 |

- **A blind reader found the second way no better.** For 82 answers, a fresh AI compared both sets of quotes without knowing which was which. Today's quotes fully back 58 answers, and the others 55. The others hold 55 stray quotes, against 12.
- **Why the score rose anyway:** it only asks whether a quote comes from the right page. Three more bad answers also passed.
- **So neither is built,** and a rise in this score needs reading before it's believed.
- **What a small fix would do:** 3 of the 5 right answers with a rejected quote differ from the page only by a typo or by British spelling.
