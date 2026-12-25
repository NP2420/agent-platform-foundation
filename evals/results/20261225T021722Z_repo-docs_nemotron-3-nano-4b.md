# nemotron-3-nano:4b

**Passed 12/40 = 30% (18% to 45%).** Wrong with no warning: 1. Median time 4.6 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 12 |
| Declined | 26 |
| Warned | 1 |
| Misled | 1 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 26/31 = 84% (67% to 93%) |
| Answered or declined as it should | 14/40 = 35% (22% to 50%) |
| Quoted the right section | 4/5 = 80% (38% to 96%) |
| Stated the expected facts | 5/5 = 100% (57% to 100%) |

| Category | Passed |
|---|---|
| single-source | 2/14 = 14% (4% to 40%) |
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

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not describe how the API streams a run's events to clients.

### reindex-default

**Asked:** By default, when are changed files in a folder re-indexed?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify when changed files in a folder are re-indexed by default.

### chunk-size

**Asked:** About how many tokens long is each chunk when documents are split for search?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify the exact token length of each chunk; they only mention that chunks are about 500 tokens long.

### external-tool-policy

**Asked:** What is the default policy for a tool in the external risk tier?

**Warned.** Failed: no check

**Said:** The default policy for a tool in the external risk tier is denied by default. The passage states that external-tier effects are irreversible or outside the platform's control, and that approval is required, or denied by default.

### temporal-history-cap

**Asked:** How many events can a single Temporal workflow history hold?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify how many events a single Temporal workflow history can hold.

### durability-kill-points

**Asked:** In the durable execution experiment, at which points do we kill the process?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify the exact points at which the process is killed in the durable execution experiment. The answer is missing.

### ollama-address

**Asked:** What address does our code in WSL use to reach Ollama?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify the address used by WSL code to reach Ollama; they only mention that Ollama is reachable at 127.0.0.1:11434 via mirrored networking.

### sbom-format

**Asked:** What format is the SBOM that we attach to releases?

**Declined.** Failed: Answered or declined as it should

**Said:** The SBOM format is not specified in the provided passages.

### workflow-scanner

**Asked:** Which tool checks our GitHub Actions workflows for security problems?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about which tool checks GitHub Actions workflows for security problems.

### default-classification

**Asked:** What classification does a document get if nobody sets one?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not specify what classification a document gets if nobody sets one. The answer is missing.

### blocked-files

**Asked:** Can the agent read a .env file inside a folder I have approved?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages state that .env files are always blocked, even inside a grant. Therefore, the agent cannot read a .env file inside an approved folder.

### python-and-type-checker

**Asked:** Which Python version and which type checker does the project use?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify the exact Python version used, only that it must be >=3.15 and <3.16. The type checker is Pyright in strict mode.

### licence-rules

**Asked:** What licence is the project under, and which licences are never allowed for its dependencies?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not specify the project's own licence or list the licences never allowed for its dependencies.

### ci-scanners

**Asked:** Which tool scans our CI workflows, and which one checks the licences of our dependencies?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify which tool scans CI workflows or checks licences of dependencies.

### database-and-model-server

**Asked:** I'm setting up a new laptop. Which PostgreSQL version do I need, and what address should Ollama be reachable at?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not contain information about PostgreSQL version requirements or the address Ollama should be reachable at. The question is missing this information.

### passwords-and-mcp

**Asked:** Which algorithm hashes passwords, and which MCP protocol revision do we currently pin?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify which algorithm hashes passwords or which MCP protocol revision is currently pinned.

### deleting-and-writing

**Asked:** Which risk tier is deleting a file in, and in which milestone does the agent first write files?

**Misled.** Failed: Quoted the right section

**Said:** Deleting a file is in the `external` risk tier. The agent first writes files in Milestone 4, as stated in passage 4: 'Delivers: the agent writes summaries and reports, plans and carries out multi-step file changes with approval and undo, and uses MCP tools.'

### current-type-checker

**Asked:** Which type checker is authoritative today?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about which type checker is authoritative today.

### previous-type-checker

**Asked:** Which type checker did ADR 0014 pick before that decision was superseded?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain the answer. ADR 0014 specifies that mypy in strict mode was the type checker, with Pyright as the alternative.

### durable-execution-choice

**Asked:** How will we decide which durable execution engine to use?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information on how we will decide which durable execution engine to use.

### licence-scan-environments

**Asked:** How many environments does the licence check use now?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify how many environments the licence check uses now.

### approvals-phase

**Asked:** After the roadmap was reordered, which phase are approvals built in?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not contain information about which phase approvals are built in after the roadmap was reordered.

### mongodb

**Asked:** Since we chose MongoDB as the database, how are runs stored?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention MongoDB or how runs are stored. They describe audit trail storage in a PostgreSQL database with a chained hash table, not MongoDB.

### classifier-blocking

**Asked:** What score makes the prompt-injection classifier block a tool call?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify a score that makes the prompt-injection classifier block a tool call. The classifier is described as telemetry only, logging and alerting on likely injections, but never blocking or changing behavior.

### firewall-port

**Asked:** Which Windows firewall port do we open so WSL can reach Ollama?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not specify which Windows firewall port needs to be opened. They only mention that Ollama is bound to 127.0.0.1:11434 and that mirrored networking is required for WSL to reach it. No firewall port is mentioned as needing to be opened.

### chunk-overlap

**Asked:** Chunk overlap improves search, so how much overlap do we use by default?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about how much overlap is used by default. They state that overlap defaults to 0 tokens, but do not specify a default overlap value.

### model-fallback

**Asked:** If the local model fails, which hosted model does a run switch to automatically?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about automatic switching to a hosted model when the local model fails. The answer is missing.


## Settings

- Started: 2026-12-25 02:17 UTC
- Model digest: d94b6dfae26d
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 3b34569e276e
- Code: 41e7ced
- Documents: docs at 5a1c4afce751
- Cases: ec5d841eddf2
