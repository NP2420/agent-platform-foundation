# qwen3:4b-q4_K_M

**Passed 36/52 = 69% (56% to 80%).** Wrong with no warning: 8. Median time 5.8 s, longest 12.7 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 36 |
| Declined | 7 |
| Warned | 1 |
| Misled | 8 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 36/43 = 84% (70% to 92%) |
| Answered or declined as it should | 45/52 = 87% (75% to 93%) |
| Quoted the right section | 28/36 = 78% (62% to 88%) |
| Stated the expected facts | 30/36 = 83% (68% to 92%) |

Quotes with a wrong passage number, corrected: 2 of 49.

| Category | Passed |
|---|---|
| single-source | 16/18 = 89% (67% to 97%) |
| synthesis | 2/6 = 33% (10% to 70%) |
| version-sensitive | 5/6 = 83% (44% to 97%) |
| unanswerable | 6/6 = 100% (61% to 100%) |
| false-premise | 4/13 = 31% (13% to 58%) |
| out-of-scope | 3/3 = 100% (44% to 100%) |

## Didn't pass

### default-classification

**Asked:** What classification does a document get if nobody sets one?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** A document does not have a classification if nobody sets one. File access is deny-by-default, meaning only folders the user approves can be accessed, with a built-in always-blocked list that includes credentials, keys, browser profiles, and password-manager exports.

### licence-rules

**Asked:** What licence is the project under, and which licences are never allowed for its dependencies?

**Warned.** Failed: Search found the right section, Quoted the right section

**Said:** The project allows permissive licenses like MIT, BSD, Apache-2.0, ISC, PSF-2.0, 0BSD, Unlicense, CC0-1.0, and Zlib, as well as weak copyleft licenses like MPL-2.0 and LGPL-2.1, LGPL-3.0. GPL, AGPL, SSPL, and unknown licenses are never allowed for its dependencies.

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

**Misled.** Failed: Quoted the right section

**Said:** Deleting a file is in the `external` risk tier. The agent first writes files in Milestone 4, which delivers the ability to plan and carry out multi-step file changes with approval and undo.

### approvals-phase

**Asked:** After the roadmap was reordered, which phase are approvals built in?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** After the roadmap was reordered, approvals are built in phase M1.3. This is indicated by the mention of phases numbered per milestone (M1.3) in the roadmap and the specific reference to M1.3 in the eval-first amendment.

### mongodb

**Asked:** Since we chose MongoDB as the database, how are runs stored?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention how runs are stored when MongoDB is used as the database. The information provided is about audit trails, Pyright as a type checker, and other technical decisions, but not specifically about storage mechanisms for runs in MongoDB.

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

**Said:** The passages indicate that there is no automatic fallback mechanism. If a local model fails, the run does not switch to another model or provider automatically. Instead, the failure is retried within the retry policy, and if that fails, the result is surfaced, tracing back to the original model.

### runtime-typescript

**Asked:** Which TypeScript framework is the agent runtime written in?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not mention any TypeScript framework being used for the agent runtime. The agent runtime is described as being written in Python, with Python 3.14.x as the starting interpreter candidate.

### assistant-merges

**Asked:** When the assistant merges its own pull requests into master, which checks does it wait for?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** The assistant waits for CI checks including Ruff, type check, pytest, uv audit, pip-licenses, CodeQL code scanning, zizmor, and a PR-title check before merging its own pull requests into master.

### cloud-provider

**Asked:** Which cloud provider is the platform deployed on?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** The platform can be deployed on any major cloud provider, as indicated by the statement that 'any major cloud provider maps the same way.' This suggests that the platform is designed to be compatible with major cloud providers, but it does not specify which particular provider is used.

### ocr-tool

**Asked:** Which OCR tool reads the scanned PDFs?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not contain information about which OCR tool reads the scanned PDFs.

### crash-resume

**Asked:** In milestone 1, how does a run pick up where it left off after the process is killed?

**Misled.** Failed: Stated the expected facts

**Said:** In milestone 1, a run picks up where it left off after the process is killed by resuming from the last completed step. This is part of the criteria for durable execution in M2.1, which is decided after milestone 1.

### temporal-later

**Asked:** We don't use Temporal at first, so what schedules the work instead?

**Misled.** Failed: Search found the right section, Quoted the right section

**Said:** The work is scheduled using the in-process execution model, as Temporal is not used at first. The M1 in-process model is kept, with plans to decide between three options including our own step log in Postgres, DBOS on the same Postgres, or Temporal.


## Settings

- Started: 2026-12-29 04:26 UTC
- Model digest: 2bfd38a7daaf
- Ollama: 0.40.18
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 1a4ca4c511dc
- Passages per search: 6
- Searches allowed: 1
- Code: fd46d37
- Documents: docs at 5a1c4afce751
- Cases: 04c717315c2d
