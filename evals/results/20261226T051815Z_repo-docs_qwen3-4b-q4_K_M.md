# qwen3:4b-q4_K_M

**Passed 27/40 = 68% (52% to 80%).** Wrong with no warning: 4. Median time 2.8 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 27 |
| Declined | 5 |
| Warned | 4 |
| Misled | 4 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 26/31 = 84% (67% to 93%) |
| Answered or declined as it should | 35/40 = 88% (74% to 95%) |
| Quoted the right section | 19/26 = 73% (54% to 86%) |
| Stated the expected facts | 22/26 = 85% (66% to 94%) |

| Category | Passed |
|---|---|
| single-source | 11/14 = 79% (52% to 92%) |
| synthesis | 1/6 = 17% (3% to 56%) |
| version-sensitive | 5/6 = 83% (44% to 97%) |
| unanswerable | 6/6 = 100% (61% to 100%) |
| false-premise | 1/5 = 20% (4% to 62%) |
| out-of-scope | 3/3 = 100% (44% to 100%) |

## Didn't pass

### ollama-address

**Asked:** What address does our code in WSL use to reach Ollama?

**Warned.** Failed: Quoted the right section

**Said:** The code in WSL uses `127.0.0.1:11434` to reach Ollama. This is confirmed in passage 1, which states that Ollama listened only on Windows `127.0.0.1:11434`.

### risk-tiers

**Asked:** What are the three risk tiers for tools?

**Warned.** Failed: no check

**Said:** The three risk tiers for tools are `read`, `write_reversible`, and `external`. The `read` tier allows no side effects and is permitted within grants. The `write_reversible` tier permits changes that can be undone, such as writing a report, and is allowed in the output folder with approval. The `external` tier involves effects outside the platform's control, like sending messages or deleting files, requiring approval or default denial.

### default-classification

**Asked:** What classification does a document get if nobody sets one?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** A document does not have a classification if nobody sets one. The default is deny-by-default access, meaning only approved folders are accessible, with a built-in list of always-blocked items.

### python-and-type-checker

**Asked:** Which Python version and which type checker does the project use?

**Warned.** Failed: Quoted the right section

**Said:** The project uses Python 3.15 and Pyright as the type checker.

### licence-rules

**Asked:** What licence is the project under, and which licences are never allowed for its dependencies?

**Warned.** Failed: Search found the right section, Quoted the right section

**Said:** The project allows permissive licenses like MIT, BSD, Apache-2.0, ISC, PSF-2.0, 0BSD, Unlicense, CC0-1.0, and Zlib, as well as weak copyleft licenses like MPL-2.0 and LGPL-2.1, LGPL-3.0. It never allows GPL, AGPL, SSPL, and unknown licenses for its dependencies.

### ci-scanners

**Asked:** Which tool scans our CI workflows, and which one checks the licences of our dependencies?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** The tool that checks the licences of our dependencies is the `licenses` CI job, which checks runtime dependencies only. The tool that scans our CI workflows is zizmor, which checks workflows for template injection, credential persistence, over-broad permissions, and unpinned actions.

### database-and-model-server

**Asked:** I'm setting up a new laptop. Which PostgreSQL version do I need, and what address should Ollama be reachable at?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention PostgreSQL versions or Ollama's address requirements. They discuss Ollama deployment, model benchmarks, and networking configurations, but not PostgreSQL.

### deleting-and-writing

**Asked:** Which risk tier is deleting a file in, and in which milestone does the agent first write files?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** Deleting a file is in the `external` risk tier. The agent first writes files in milestone M1.6, as the `search_files` tool is introduced there.

### approvals-phase

**Asked:** After the roadmap was reordered, which phase are approvals built in?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** After the roadmap was reordered, approvals are built in phase M1.3. This is indicated by the mention of phases numbered per milestone (M1.3) in the roadmap and the specific reference to M1.3 in the eval-first amendment.

### mongodb

**Asked:** Since we chose MongoDB as the database, how are runs stored?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention how runs are stored when MongoDB is used as the database. The information provided is about audit trails, Pyright as a type checker, and other technical decisions, but there is no specific detail about MongoDB storage for runs.

### classifier-blocking

**Asked:** What score makes the prompt-injection classifier block a tool call?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about a specific score that makes the prompt-injection classifier block a tool call. The classifier is described as telemetry, logging and alerting on likely injections but not blocking, allowing, or changing anything.

### firewall-port

**Asked:** Which Windows firewall port do we open so WSL can reach Ollama?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not mention which Windows firewall port needs to be opened for WSL to reach Ollama. The decision document mentions that Ollama stays bound to loopback and no firewall openings are needed, but it does not specify a particular port.

### model-fallback

**Asked:** If the local model fails, which hosted model does a run switch to automatically?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages indicate that there is no automatic fallback mechanism when a local model fails. Specifically, it states: "A run never switches to another model or provider because a call failed. The failure is retried within the \[retry policy](runtime.md#retries) and then surfaced, so every result can be traced to the model that produced it..." This means the run does not automatically switch to a hosted model but instead retries the same model or handles the failure according to the retry policy.


## Settings

- Started: 2026-12-26 05:18 UTC
- Model digest: 2bfd38a7daaf
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 1a4ca4c511dc
- Code: 6ddeaf0
- Documents: docs at 5a1c4afce751
- Cases: b0c3d5c87960
