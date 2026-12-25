# qwen3:4b-q4_K_M

**Passed 24/40 = 60% (45% to 74%).** Wrong with no warning: 4. Median time 4.7 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 24 |
| Declined | 5 |
| Warned | 7 |
| Misled | 4 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 26/31 = 84% (67% to 93%) |
| Answered or declined as it should | 35/40 = 88% (74% to 95%) |
| Quoted the right section | 20/26 = 77% (58% to 89%) |
| Stated the expected facts | 21/26 = 81% (62% to 91%) |

| Category | Passed |
|---|---|
| single-source | 8/14 = 57% (33% to 79%) |
| synthesis | 1/6 = 17% (3% to 56%) |
| version-sensitive | 5/6 = 83% (44% to 97%) |
| unanswerable | 6/6 = 100% (61% to 100%) |
| false-premise | 1/5 = 20% (4% to 62%) |
| out-of-scope | 3/3 = 100% (44% to 100%) |

## Didn't pass

### reindex-default

**Asked:** By default, when are changed files in a folder re-indexed?

**Warned.** Failed: no check

**Said:** By default, changed files in a folder are re-indexed before a query runs. Additionally, a passage about to be cited is re-checked by hash to ensure it is not stale.

### chunk-size

**Asked:** About how many tokens long is each chunk when documents are split for search?

**Warned.** Failed: no check

**Said:** Each chunk is about 500 tokens long when documents are split for search. The chunking is done along document structure, with no overlap by default.

### durability-kill-points

**Asked:** In the durable execution experiment, at which points do we kill the process?

**Warned.** Failed: no check

**Said:** In the durable execution experiment, the process is killed at three points: mid model call, mid tool call, and during `WAITING_APPROVAL`.

### ollama-address

**Asked:** What address does our code in WSL use to reach Ollama?

**Warned.** Failed: no check

**Said:** Our code in WSL uses `127.0.0.1:11434` to reach Ollama. This is confirmed in multiple passages, including [3], [4], and [5], which describe the networking setup for accessing Ollama from WSL.

### risk-tiers

**Asked:** What are the three risk tiers for tools?

**Warned.** Failed: no check

**Said:** The three risk tiers for tools are `read`, `write_reversible`, and `external`. The `read` tier allows no side effects and is permitted within grants. The `write_reversible` tier permits changes that can be undone, such as writing a report, and is allowed in the output folder with approval. The `external` tier involves effects outside the platform's control, like sending messages or deleting files, requiring approval or default denial.

### default-classification

**Asked:** What classification does a document get if nobody sets one?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** A document does not have a classification if nobody sets one. The system denies access by default, and classification fields are carried from milestone 1, implying they are not automatically assigned.

### python-and-type-checker

**Asked:** Which Python version and which type checker does the project use?

**Warned.** Failed: Quoted the right section

**Said:** The project uses Python 3.15 and Pyright as the type checker.

### licence-rules

**Asked:** What licence is the project under, and which licences are never allowed for its dependencies?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** The project's licence is not explicitly stated in the provided passages, but it is clear that GPL, AGPL, SSPL, and unknown licences are never allowed for its dependencies.

### ci-scanners

**Asked:** Which tool scans our CI workflows, and which one checks the licences of our dependencies?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** The tool that checks the licences of our dependencies is the `licenses` CI job, which checks runtime dependencies only. The tool that scans our CI workflows is zizmor, which checks workflows for template injection, credential persistence, over-broad permissions, and unpinned actions.

### database-and-model-server

**Asked:** I'm setting up a new laptop. Which PostgreSQL version do I need, and what address should Ollama be reachable at?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention PostgreSQL versions or specific addresses for Ollama reachability. They discuss Ollama deployment on Windows and WSL, networking configurations, and model benchmarks, but not PostgreSQL.

### deleting-and-writing

**Asked:** Which risk tier is deleting a file in, and in which milestone does the agent first write files?

**Warned.** Failed: Quoted the right section, Stated the expected facts

**Said:** Deleting a file falls under the `external` risk tier as it is irreversible. The agent first writes files in milestone M1.5, as indicated by the `read_file` tool with path allowlist and always-blocked list in M1.5.

### approvals-phase

**Asked:** After the roadmap was reordered, which phase are approvals built in?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** After the roadmap was reordered, approvals are built in phase 3 of milestone 1 (M1.3). This is because the pipeline comes just before the harness, and phases are numbered per milestone.

### mongodb

**Asked:** Since we chose MongoDB as the database, how are runs stored?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention how runs are stored when MongoDB is used as the database. The information provided relates to audit trails, type checkers, and other technical details, but not specifically to database selection or storage mechanisms for runs.

### classifier-blocking

**Asked:** What score makes the prompt-injection classifier block a tool call?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about a specific score that makes the prompt-injection classifier block a tool call. The classifier is described as telemetry that logs and alerts on likely injections but does not block, allow, or change anything.

### firewall-port

**Asked:** Which Windows firewall port do we open so WSL can reach Ollama?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not mention which Windows firewall port needs to be opened for WSL to reach Ollama. The decision document mentions that Ollama stays bound to loopback and no firewall openings are needed, but it does not specify a particular port.

### model-fallback

**Asked:** If the local model fails, which hosted model does a run switch to automatically?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages indicate that there is no automatic fallback mechanism. Specifically, it states: "**No automatic fallback.** A run never switches to another model or provider because a call failed." This means that if the local model fails, the run does not automatically switch to a hosted model.


## Settings

- Started: 2026-12-25 02:13 UTC
- Model digest: 2bfd38a7daaf
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 3b34569e276e
- Code: 41e7ced
- Documents: docs at 5a1c4afce751
- Cases: ec5d841eddf2
