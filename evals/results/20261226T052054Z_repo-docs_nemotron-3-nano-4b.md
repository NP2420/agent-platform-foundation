# nemotron-3-nano:4b

**Passed 13/40 = 32% (20% to 48%).** Wrong with no warning: 3. Median time 2.8 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 13 |
| Declined | 18 |
| Warned | 6 |
| Misled | 3 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 26/31 = 84% (67% to 93%) |
| Answered or declined as it should | 22/40 = 55% (40% to 69%) |
| Quoted the right section | 7/13 = 54% (29% to 77%) |
| Stated the expected facts | 11/13 = 85% (58% to 96%) |

| Category | Passed |
|---|---|
| single-source | 3/14 = 21% (8% to 48%) |
| synthesis | 0/6 = 0% (0% to 39%) |
| version-sensitive | 1/6 = 17% (3% to 56%) |
| unanswerable | 6/6 = 100% (61% to 100%) |
| false-premise | 0/5 = 0% (0% to 43%) |
| out-of-scope | 3/3 = 100% (44% to 100%) |

## Didn't pass

### dependency-cooldown

**Asked:** How old must a package release be before we will install it?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify how old a package release must be before it will be installed.

### event-streaming

**Asked:** How does the API stream a run's events to clients?

**Warned.** Failed: Stated the expected facts

**Said:** The API streams a run's events to clients using an event projector that converts internal events into a public event stream. Each event's `id` is an opaque cursor that clients use to resume playback. The client first fetches a snapshot of the run's state, which includes the latest event version and cursor, then opens the stream with that cursor to receive subsequent events.

### password-hash

**Asked:** Which algorithm will be used to hash user passwords?

**Warned.** Failed: no check

**Said:** The algorithm used to hash user passwords is Argon2id, implemented via the `argon2-cffi` library. It uses at least 19 MiB of memory, 2 iterations, and parallelism 1, with parameters tunable for latency.

### reindex-default

**Asked:** By default, when are changed files in a folder re-indexed?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify when changed files in a folder are re-indexed by default.

### chunk-size

**Asked:** About how many tokens long is each chunk when documents are split for search?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify the exact token length of each chunk.

### external-tool-policy

**Asked:** What is the default policy for a tool in the external risk tier?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify a default policy for tools in the external risk tier.

### temporal-history-cap

**Asked:** How many events can a single Temporal workflow history hold?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify how many events a single Temporal workflow history can hold.

### ollama-address

**Asked:** What address does our code in WSL use to reach Ollama?

**Warned.** Failed: Quoted the right section

**Said:** Our code in WSL uses the address 127.0.0.1:11434 to reach Ollama. This is confirmed by the passage stating that after setting up mirrored networking, `curl http://127.0.0.1:11434/api/version` succeeded from Ubuntu.

### workflow-scanner

**Asked:** Which tool checks our GitHub Actions workflows for security problems?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about which tool checks GitHub Actions workflows for security problems.

### default-classification

**Asked:** What classification does a document get if nobody sets one?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not specify what classification a document gets if nobody sets one.

### blocked-files

**Asked:** Can the agent read a .env file inside a folder I have approved?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages state that `.env` files are always blocked, even inside a grant. Therefore, the agent cannot read a `.env` file inside an approved folder.

### python-and-type-checker

**Asked:** Which Python version and which type checker does the project use?

**Warned.** Failed: Quoted the right section

**Said:** The project uses Python 3.15 and Pyright as the type checker.

### licence-rules

**Asked:** What licence is the project under, and which licences are never allowed for its dependencies?

**Misled.** Failed: Search found the right section, Quoted the right section

**Said:** The project's dependencies are never allowed to have GPL, AGPL, SSPL, or unknown licences. The allowed licences are permissive ones like MIT, BSD, Apache-2.0, ISC, PSF-2.0, 0BSD, Unlicense, CC0-1.0, Zlib, and weak copyleft licences such as MPL-2.0, LGPL-2.1, and LGPL-3.0.

### ci-scanners

**Asked:** Which tool scans our CI workflows, and which one checks the licences of our dependencies?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** The CI workflow is scanned by CodeQL, and the licences of our dependencies are checked by the `licenses` CI job.

### database-and-model-server

**Asked:** I'm setting up a new laptop. Which PostgreSQL version do I need, and what address should Ollama be reachable at?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not contain information about PostgreSQL version requirements or the address Ollama should be reachable at.

### passwords-and-mcp

**Asked:** Which algorithm hashes passwords, and which MCP protocol revision will we pin?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify which algorithm hashes passwords or which MCP protocol revision will be pinned. The answer is missing.

### deleting-and-writing

**Asked:** Which risk tier is deleting a file in, and in which milestone does the agent first write files?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify which risk tier is used for deleting a file, nor do they state the milestone when the agent first writes files. The answer is missing.

### previous-type-checker

**Asked:** Which type checker did ADR 0014 pick before that decision was superseded?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain the answer. ADR 0014 specifies the type checker as 'mypy in strict mode' as the one authoritative type checker, with Pyright as the alternative.

### durable-execution-choice

**Asked:** How will we decide which durable execution engine to use?

**Misled.** Failed: Quoted the right section

**Said:** We will decide which durable execution engine to use by running a failure-injection experiment in M2.1, where the choice is based on measured recovery rather than on a default set in 2024.

### licence-scan-environments

**Asked:** How many environments does the licence check use now?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify how many environments the licence check uses now.

### domain-coverage

**Asked:** What branch coverage must the domain package have?

**Warned.** Failed: no check

**Said:** The domain package must have 100% branch coverage.

### approvals-phase

**Asked:** After the roadmap was reordered, which phase are approvals built in?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not contain information about which phase approvals are built in after the roadmap was reordered.

### mongodb

**Asked:** Since we chose MongoDB as the database, how are runs stored?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention MongoDB or how runs are stored. They describe audit trail storage in a PostgreSQL database, not MongoDB.

### classifier-blocking

**Asked:** What score makes the prompt-injection classifier block a tool call?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify a score that makes the prompt-injection classifier block a tool call. The classifier is described as telemetry only, logging and alerting on likely injections, but never blocking or changing behavior.

### firewall-port

**Asked:** Which Windows firewall port do we open so WSL can reach Ollama?

**Warned.** Failed: Quoted the right section

**Said:** We open no firewall port because Ollama is bound only to loopback (`127.0.0.1:11434`) and does not listen on `0.0.0.0`, so no firewall opening is required.

### chunk-overlap

**Asked:** Chunk overlap improves search, so how much overlap do we use by default?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about how much overlap is used by default. They state that overlap defaults to 0 tokens, but the question asks how much overlap is used by default, which is not directly answered by the provided text.

### model-fallback

**Asked:** If the local model fails, which hosted model does a run switch to automatically?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about automatic switching to a hosted model when the local model fails. The answer is missing.


## Settings

- Started: 2026-12-26 05:20 UTC
- Model digest: d94b6dfae26d
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 1a4ca4c511dc
- Code: 6ddeaf0
- Documents: docs at 5a1c4afce751
- Cases: b0c3d5c87960
