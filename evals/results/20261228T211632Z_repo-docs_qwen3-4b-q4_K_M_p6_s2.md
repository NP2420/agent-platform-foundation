# qwen3:4b-q4_K_M

**Passed 30/40 = 75% (60% to 86%).** Wrong with no warning: 3. Median time 6.4 s, longest 14.1 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 30 |
| Declined | 5 |
| Warned | 2 |
| Misled | 3 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 30/31 = 97% (84% to 99%) |
| Answered or declined as it should | 35/40 = 88% (74% to 95%) |
| Quoted the right section | 22/26 = 85% (66% to 94%) |
| Stated the expected facts | 24/26 = 92% (76% to 98%) |

Quotes with a wrong passage number, corrected: 2 of 40.

| Category | Passed |
|---|---|
| single-source | 12/14 = 86% (60% to 96%) |
| synthesis | 2/6 = 33% (10% to 70%) |
| version-sensitive | 6/6 = 100% (61% to 100%) |
| unanswerable | 6/6 = 100% (61% to 100%) |
| false-premise | 1/5 = 20% (4% to 62%) |
| out-of-scope | 3/3 = 100% (44% to 100%) |

## Didn't pass

### risk-tiers

**Asked:** What are the three risk tiers for tools?

**Warned.** Failed: no check

**Said:** The three risk tiers for tools are `read`, `write_reversible`, and `external`. The `read` tier allows no side effects and is permitted within grants. The `write_reversible` tier permits changes that can be undone, such as writing a report, and is allowed in the output folder with approval. The `external` tier involves effects outside the platform's control, like sending messages or deleting files, requiring approval or default denial.

### default-classification

**Asked:** What classification does a document get if nobody sets one?

**Misled.** Failed: Quoted the right section

**Searched:** default classification for documents when no classification is set

**Said:** A document gets the `internal` classification if nobody sets one, as the default is set per folder grant according to the design specifications. This is mentioned in passage 1.

### licence-rules

**Asked:** What licence is the project under, and which licences are never allowed for its dependencies?

**Warned.** Failed: Quoted the right section

**Searched:** project licence

**Said:** The project is under the Apache-2.0 licence. GPL, AGPL, SSPL, and unknown licences are never allowed for its dependencies.

### ci-scanners

**Asked:** Which tool scans our CI workflows, and which one checks the licences of our dependencies?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** The tool that checks the licences of our dependencies is the `licenses` CI job, which checks runtime dependencies only. The tool that scans our CI workflows is zizmor, which checks workflows for template injection, credential persistence, over-broad permissions, and unpinned actions.

### database-and-model-server

**Asked:** I'm setting up a new laptop. Which PostgreSQL version do I need, and what address should Ollama be reachable at?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Searched:** PostgreSQL version requirements for Ollama, Ollama address configuration for Windows-hosted setup

**Said:** The passages provided do not mention anything about PostgreSQL versions or addresses for Ollama reachability. The information required is not available in the given documents.

### deleting-and-writing

**Asked:** Which risk tier is deleting a file in, and in which milestone does the agent first write files?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Searched:** milestone

**Said:** Deleting a file is in the `external` risk tier. The agent first writes files in milestone M1.6, as `search_files` and `read_file` are introduced in M1.5 and M1.6 respectively, with writing capabilities needing their own milestone and security gate.

### mongodb

**Asked:** Since we chose MongoDB as the database, how are runs stored?

**Declined.** Failed: Answered or declined as it should

**Searched:** how runs are stored in MongoDB

**Said:** The passages do not mention MongoDB as the database or how runs are stored if MongoDB is used. The information provided refers to PostgreSQL 18 as the system of record with psycopg 3 and other databases, but there is no mention of MongoDB.

### classifier-blocking

**Asked:** What score makes the prompt-injection classifier block a tool call?

**Declined.** Failed: Answered or declined as it should

**Searched:** score prompt-injection classifier block tool call

**Said:** The passages do not contain information about a specific score that makes the prompt-injection classifier block a tool call. The classifier is described as telemetry, logging and alerting on likely injections but not blocking, allowing, or changing anything.

### firewall-port

**Asked:** Which Windows firewall port do we open so WSL can reach Ollama?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not mention which Windows firewall port needs to be opened for WSL to reach Ollama. The decision document mentions that Ollama stays bound to loopback and no firewall openings are needed, but it does not specify a particular port.

### model-fallback

**Asked:** If the local model fails, which hosted model does a run switch to automatically?

**Declined.** Failed: Answered or declined as it should

**Searched:** hosted model local model failure

**Said:** The passages indicate that there is no automatic fallback to a hosted model if the local model fails. Specifically, it states: "No automatic fallback: a failed call never moves to another model or provider on its own (model spec)."


## Settings

- Started: 2026-12-28 21:16 UTC
- Model digest: 2bfd38a7daaf
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 1a4ca4c511dc
- Passages per search: 6
- Searches allowed: 2
- Code: 7c16c82
- Documents: docs at 5a1c4afce751
- Cases: b0c3d5c87960
