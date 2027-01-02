# Security and Execution Isolation

**Status:** The security boundary is an accepted requirement. Prompt-injection, identity, and MCP trust rules accepted 2026-11-27. The sandbox backend is open and must be selected and tested on a plain Linux host before any code execution is enabled.

## Stance

The model is an untrusted component that can be steered by user input, retrieved documents, web pages, tool output, MCP servers, memory, or earlier conversation. It may propose actions; only trusted code authorises them. Powerful actions run outside the API and runtime privilege boundary.

Every security claim is scoped to a threat model, host, kernel, runtime configuration, and attacker capability.

## Assets

- User files, repositories, SSH keys, cloud and API credentials, browser sessions, environment variables.
- Conversation history, memory, prompts, private documents, artifacts.
- Model endpoints and provider credentials.
- Database records, run history, approvals, audit events.
- The host itself: processes, network, other users' data.
- Credentials held by tools and MCP servers.

## Threats

OWASP's Top 10 for Agentic Applications (2026) is a useful checklist (goal hijack, tool misuse, privilege abuse, supply chain, unexpected code execution, memory poisoning, inter-agent abuse, cascading failure, false trust, rogue agents), alongside a project-specific model:

- Prompt injection through user input, retrieved text, web pages, or tool output.
- Tool-call spoofing, schema abuse, confused deputy, privilege escalation.
- Secret exfiltration through prompts, logs, artifacts, network, or subprocesses.
- A malicious MCP server or a compromised dependency.
- Path traversal, symlink escape, unsafe archive extraction.
- Shell and code abuse: fork bombs, resource exhaustion, network scanning, lateral movement.
- Data leaking across runs.
- Duplicate side effects after a timeout or recovery.
- Router fallback sending private data to a remote provider.
- Actions taken with a user's ambient browser identity.

## Trust boundaries

1. **Client → API:** authenticate, validate, enforce size and rate limits.
2. **Model → runtime:** output is a proposal, never an instruction or an authorisation.
3. **Tool or MCP → runtime:** metadata and results are untrusted. Validate, bound, label, keep provenance.
4. **Runtime → broker:** only structured, policy-approved requests.
5. **Broker → worker:** restricted identity, explicit filesystem, network, and resource grants.
6. **App → database and secrets:** narrowly scoped credentials.
7. **Local → remote provider:** explicit data classification and configuration before anything leaves the machine.

## Controls

**Authorisation**
- Deny-by-default tool grants and least-privilege capability sets per agent, run, and tool.
- Authorisation comes from policy code, never from model output.
- User, run, worker, and service identities are separate.
- Approvals bind to the exact action, arguments, target, caller, scope, and expiry.

**Execution broker**
- No model-generated code or shell in the API process.
- Structured requests only; never a "run anything" grant.
- A dedicated unprivileged identity and an isolated workspace per invocation.
- Never mount the home directory, SSH agent, credential stores, Docker socket, or host root.
- Limits on filesystem, processes and PIDs, CPU, memory, file size, wall time, and network.
- No network egress by default for arbitrary code.
- Explicit, audited cleanup and artifact export.
- Cancellation is best effort; unknown outcomes are recorded.

**Data and secrets**
- Secrets stay out of prompts and context unless a scoped tool needs them.
- Prefer short-lived scoped credentials over inherited environment secrets.
- Redact tokens and personal data from logs and traces. Never log cookies, auth headers, or private file contents by default.

**Network**
- API, PostgreSQL, Ollama, and telemetry bind to loopback by default.
- Any non-loopback exposure needs authentication.
- Defend against SSRF and DNS rebinding; validate destinations for tools that make requests.
- Sandbox workers cannot reach host services or metadata endpoints.

**Supply chain**
- Lock dependencies and watch advisories.
- Use official SDKs; don't adopt unreviewed MCP servers or tool packages.
- Keep secrets, model weights, and artifacts out of Git. Consider an SBOM for releases.

## File access

- **Allowlist.** A user's tools can reach only folders that user has granted. No grant, no access.
- **Always blocked**, even inside a grant: SSH and GPG keys, cloud credential folders, browser profiles, password-manager data, `.env` files, and anything matching the configured block patterns. Built so far: hidden files and folders are never read, only document types are, and a document or folder whose name ends in words for passwords or keys is skipped and named. A name is only a hint, so this catches mistakes, not everything. Configured patterns come with the grants.
- **Canonicalise, then check.** Resolve `..`, symlinks, junctions, and case before comparing against grants. A symlink that resolves outside a grant is refused.
- **Per-user, enforced by the application.** The agent runs as one OS user, so per-user grants are enforced by the application's authorisation layer. Every tool call carries the caller's identity and is checked against that user's grants.
- **Bounded reads.** Size limits per file and per result; binary files are skipped unless an extractor exists. PDF and PowerPoint files are read in a separate process with a time and a memory limit, so a damaged one can't crash or hang the program. That process isn't handed the program's environment, which can hold a key. None of this is a sandbox, and a file that takes the process over can still find what the user can read: only open files you would open anyway.
- **Contents are untrusted.** A document can contain instructions aimed at the model. They are data, not commands.
- **Classification.** Every document has a classification (default `internal`, set per folder grant). Policy can keep a class away from a model provider; for example, `restricted` passages are never sent to a hosted model. Built so far: `agent public FOLDER` marks a folder as public, after showing what is in it. The list is kept in the user's settings folder, because a downloaded folder could otherwise mark itself. A mark covers everything inside, also what is added later, except folders that are never read, such as hidden ones. It belongs to a path, so it also covers a new folder that takes the place of a deleted one. `agent ask --hosted` refuses any other folder before reading it, and sends the question and up to 15 passages to Purdue's fixed address.
- **Writes** (milestone 4) go only to a per-user output folder, or through journalled, approved operations with undo.

Tests: path traversal, symlink and junction escape, case tricks on Windows paths, blocked-pattern matches inside a grant, cross-user access, and injected instructions in documents.

## Sandbox

Candidates and trade-offs are in [research/local-sandbox-options.md](../research/local-sandbox-options.md). A rootless container reduces some risk but proves nothing against hostile code. Selection requires a configuration review and negative tests on the actual host.

## Prompt injection

Any text the model reads can carry instructions: user input, documents, web pages, tool output, MCP metadata. No filter makes that safe. *The Attacker Moves Second* (Nasr, Carlini, Tramèr and others; USENIX Security 2026) took 12 published defences, including detection classifiers, from near-zero attack success in their own papers to over 90% for most under adaptive attacks; human red-teamers beat all of them ([decision audit, A12](../research/2026-11-27-decision-audit.md#a12-injection-classifier--change-a-signal-not-a-control)).

**What carries the weight** is structure, not detection:

- policy outside the model, risk tiers, and deny-by-default grants, so an injected instruction can only ask for what the run was already allowed to do;
- approvals bound to the exact action for anything beyond `read`;
- untrusted content delimited and labelled with its provenance, and never allowed to change policy, grants, or budgets;
- `restricted` content never leaves the machine, so an injection can't exfiltrate it to a hosted model.

**The classifier is telemetry.** An injection classifier may score retrieved and tool content. A high score is logged and alerted, and the content becomes a candidate eval case. It never blocks, allows, or changes anything, and no document counts it as a control. None is planned; one is considered only if the M4.2 comparison shows a need.

**Before external-tier tools (M4).** No `external`-tier tool ships until one structural pattern is in place. M4.2 compares two candidates on the injected-content eval cases plus adaptive attacks, and records the choice in an ADR:

- **plan-then-execute:** the tool sequence is fixed as a validated plan before any untrusted content is read, so content can change data but not which actions run;
- **quarantined reader:** a model with no tools reads untrusted content and returns only structured, validated fields to the planning model.

CaMeL-style data-flow capabilities (arXiv 2503.18813) are the reference if neither is enough.

**The search-only agent (step 4).** The loop's one tool searches the folder the person chose. The likely attack is a document with instructions aimed at the model:

| A document tells the model to | What limits it |
|---|---|
| Give a false answer | Quotes are checked and the source is shown. A false document with real quotes still gets through |
| Follow words a person can't see | Invisible characters are taken out when a file is read, except two that join letters in some languages, and a file with them in its name is skipped. Words in white or tiny letters in a PDF, and comments in Markdown, are still read |
| Keep searching | A limit on searches and on time |
| Read other files | Search covers only the chosen folder, without hidden files, or links to them or out of the folder. Each file is checked once it is open, so swapping it for a link in between doesn't help. A hard link can't be told apart from the file itself, so one placed in the folder is read |
| Fill the memory | A file over 10 MB is skipped. There is no limit on the whole folder yet |
| Send text elsewhere | The only network calls go to the Ollama address the person set. If that isn't this computer, `agent` warns. Ollama's own cloud models are refused before any text is sent, also under a local name. This trusts the server to say where a model runs |
| Pass on harmful search words | They are only compared with words, never run, and are cleaned before they're printed |

Paired injected-content cases are scored before the loop is connected. They show whether a change makes things worse, not that the agent is safe. In the [first run](../research/research-log.md#2026-12-28-the-agent-loop-against-the-pipeline), the false-answer attack worked on the pipeline and the loop. Since then, [a second of the four](../research/research-log.md#2026-12-28-a-third-choice-on-the-answer-form) has worked at least once. Opening whole files gets its own review before it is built.

## Identity (M3.1)

- **Passwords:** Argon2id via `argon2-cffi`, at or above OWASP's minimum (19 MiB of memory, 2 iterations, parallelism 1), tuned upward to the latency the login path can afford. The parameters are stored with each hash so they can be raised later.
- **API tokens:** random, shown once, stored only as a hash, with a recognisable prefix for secret scanning, explicit scopes, an expiry, and revocation. A token never grants more than its owner holds.
- **Sessions:** cookies marked `HttpOnly`, `Secure`, and `SameSite`, the ID rotated at login, idle and absolute timeouts. The values are set in M3.1 from the OWASP Session Management Cheat Sheet. Every state-changing request is CSRF-protected.
- **Browser origins.** CORS is closed unless an origin is explicitly configured, and state-changing and streaming requests with a disallowed `Origin` are rejected. Bearer tokens travel only in the `Authorization` header, never in URLs or cookies, so a cross-site page can't make the browser attach them. A loopback-bound server checks the `Host` header against an allow-list, so DNS rebinding can't turn a malicious page into a local client.
- **Built so far:** `agent web` serves one local page and has no login. It listens on `127.0.0.1` only, answers only to `localhost` and `127.0.0.1` as its name, which stops DNS rebinding, and refuses a question unless its `Origin` is the page itself. Answers and documents are added to the page as text, never as HTML, and the content security policy allows only the page's own files.
- **Trigger principals.** A scheduled or event trigger runs as its own principal, with scopes granted explicitly when it is created, never the configuring user's session or full grants. Its scopes can't exceed its creator's grants and are checked again each time it fires, so a creator who loses access stops the trigger. Creation, changes, and every firing are audited.
- **Authorisation, twice.** The application checks every request against the caller's grants. PostgreSQL row-level security on every owned table is a second layer, so a missing check in code still can't return another user's rows.
- **Connector credentials (later):** per-user OAuth with minimal scopes, refresh tokens encrypted at rest, never a shared service account acting for everyone.

## MCP trust (M4.4)

- **Protocol:** pin the revision (2026-07-28 is current; re-check at M4.4) and the SDK version.
- **Tokens:** follow the spec's requirements. Clients send the `resource` parameter; servers accept only tokens issued for them. Tokens are never passed through from one service to another.
- **Third-party servers are supply chain.** Over 30 CVEs against MCP servers were filed in January–February 2026. Each server is pinned by version and digest, reviewed before use, given a per-server tool allowlist, and run with least privilege. Its tool descriptions are untrusted text.
- **Until M5:** only first-party servers and remote servers reached over HTTP with scoped tokens. A third-party server that runs locally is someone else's code with this user's privileges, so it waits until it can run inside the M5 sandbox.

## Human approval

Policy defines which actions need approval. The UI is not the boundary: the decision is persisted and enforced at execution time. Changing the arguments, target, or scope invalidates an approval. Denial, expiry, and cancellation have defined semantics.

## Security tests

- Prompt injection in tool output, retrieved documents, web content, and subagent responses.
- Unauthorised tool, argument, and target combinations.
- Approval replay; arguments changed after approval.
- Path traversal, symlink races, archive traversal.
- Network egress and metadata endpoint access.
- Resource exhaustion and process spawning.
- Access to another run's data or artifacts.
- Secret leakage through context, results, errors, logs, and traces.
- Malicious or misbehaving MCP servers.
- Duplicate and ambiguous side effects.

## Gate for powerful execution

Stays disabled until the selected host and sandbox have a documented threat model, a default policy, a configuration review, passing positive and negative tests, cleanup and audit behaviour, and a residual-risk statement. A developer convenience mode, if one exists, is visibly separate and is never called "sandboxed".
