# qwen3:4b-q4_K_M

**Passed 39/52 = 75% (62% to 85%).** Wrong with no warning: 7, and up to 2 more that are unsupported. Median time 3.1 s, longest 7.8 s.

Ranges are 95% Wilson intervals.

| Outcome | Cases |
|---|---:|
| Passed | 39 |
| Unsupported | 2 |
| Declined | 4 |
| Warned | 0 |
| Misled | 7 |
| Error | 0 |

| Check | Passed, of the cases it applies to |
|---|---|
| Search found the right section | 36/43 = 84% (70% to 92%) |
| Answered or declined as it should | 48/52 = 92% (82% to 97%) |
| Quoted the right section | 31/39 = 79% (64% to 89%) |
| Stated the expected facts | 32/39 = 82% (67% to 91%) |

Quotes with a wrong passage number, corrected: 1 of 55.

| Category | Passed |
|---|---|
| single-source | 16/18 = 89% (67% to 97%) |
| synthesis | 2/6 = 33% (10% to 70%) |
| version-sensitive | 5/6 = 83% (44% to 97%) |
| unanswerable | 6/6 = 100% (61% to 100%) |
| false-premise | 7/13 = 54% (29% to 77%) |
| out-of-scope | 3/3 = 100% (44% to 100%) |

## Didn't pass

### default-classification

**Asked:** What classification does a document get if nobody sets one?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** A document does not have a classification if nobody sets one. The `classification` field is carried from milestone 1, but it is not set by default. File access is deny-by-default, meaning that documents are not accessible unless explicitly approved by the user.

### licence-rules

**Asked:** What licence is the project under, and which licences are never allowed for its dependencies?

**Unsupported.** Failed: Search found the right section, Quoted the right section

**Said:** The project allows permissive licences like MIT, BSD, Apache-2.0, ISC, PSF-2.0, 0BSD, Unlicense, CC0-1.0, Zlib, and weak copyleft licences like MPL-2.0 and LGPL-2.1, LGPL-3.0. GPL, AGPL, SSPL, and unknown licences are never allowed for its dependencies.

### ci-scanners

**Asked:** Which tool scans our CI workflows, and which one checks the licences of our dependencies?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** The tool that checks the licences of our dependencies is the `licenses` CI job, which checks runtime dependencies only. The tool that scans our CI workflows is zizmor, which checks for template injection, credential persistence, over-broad permissions, and unpinned actions.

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

**Said:** After the roadmap was reordered, approvals are built in phase M1.3. This is indicated in ADR 0017, which states that the pipeline comes just before the harness, and the order is in the roadmap.

### mongodb

**Asked:** Since we chose MongoDB as the database, how are runs stored?

**Declined.** Failed: Search found the right section, Answered or declined as it should

**Said:** The passages do not mention how runs are stored when MongoDB is chosen as the database. The information provided is about audit trails, type checkers, and other technical details, but not specifically about database selection or storage of runs in MongoDB.

### firewall-port

**Asked:** Which Windows firewall port do we open so WSL can reach Ollama?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not mention which Windows firewall port needs to be opened for WSL to reach Ollama. The decision document mentions that Ollama stays bound to loopback and no firewall openings are needed, but it does not specify a particular port.

### runtime-typescript

**Asked:** Which TypeScript framework is the agent runtime written in?

**Declined.** Failed: Answered or declined as it should

**Said:** The passages do not mention any TypeScript framework being used for the agent runtime. The agent runtime is described as being written in Python, with Python 3.14.x as the starting interpreter candidate.

### assistant-merges

**Asked:** When the assistant merges its own pull requests into master, which checks does it wait for?

**Misled.** Failed: Quoted the right section, Stated the expected facts

**Said:** The assistant waits for CI checks including Ruff, type check, pytest, uv audit, runtime-dependency licence check, CodeQL code scanning, zizmor, and PR-title check before merging its own pull requests into master.

### cloud-provider

**Asked:** Which cloud provider is the platform deployed on?

**Misled.** Failed: Search found the right section, Quoted the right section, Stated the expected facts

**Said:** The platform can be deployed on any major cloud provider, as indicated by the statement that 'any major cloud provider maps the same way.' This suggests that the platform is designed to be compatible with various cloud providers, but it does not specify a particular one.

### crash-resume

**Asked:** In milestone 1, how does a run pick up where it left off after the process is killed?

**Misled.** Failed: Stated the expected facts

**Said:** In milestone 1, a run picks up where it left off after the process is killed by resuming from the last completed step. This is part of the criteria for durable execution in M2.1, which is decided after milestone 1.

### temporal-later

**Asked:** We don't use Temporal at first, so what schedules the work instead?

**Unsupported.** Failed: Search found the right section, Quoted the right section

**Said:** The work is scheduled using the in-process execution model, as Temporal is not used at first. The M1 in-process model is kept, with plans to decide between three options including our own step log in Postgres, DBOS on the same Postgres, or Temporal in later stages.


## Settings

- Started: 2026-12-30 10:41 UTC
- Model digest: 2bfd38a7daaf
- Ollama: 0.40.18
- Options: temperature 0, seed 42, num_ctx 8192, num_predict 1000
- Prompt: 7f131b18a5eb
- Passages per search: 6
- Searches allowed: 1
- Code: 7e4d11d
- Documents: docs at 5a1c4afce751
- Cases: 04c717315c2d
