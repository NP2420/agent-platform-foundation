# ADR 0020: Data and Model Governance

- **Status:** Accepted; amended 2026-12-26; corpus superseded by [ADR 0025](0025-lecture-slides-and-search-without-a-database.md)
- **Date:** 2026-11-27
- **Supersedes:** the corpus list in [ADR 0011](0011-file-agent-reference-use-case.md), which predates the shift to equipment manuals

## Context

A production system has to answer, for any answer it gives: which document version it came from, whether we were allowed to use that document and model, and whether the data went anywhere it shouldn't. The repository is public, so the corpus and eval data also need rules about what may be committed.

## Decision

**Classification.** Every document is `public`, `internal`, or `restricted`. The default is `internal`, set per folder grant. `restricted` content is never sent to a hosted model, never captured in debug payloads, and its reads are audited ([security spec](../design/security.md#file-access), [observability spec](../design/observability.md#audit-trail)).

**Public corpus.** Equipment manuals and the PostgreSQL 18 and 19 manuals.

- **Manuals:** only US Army technical manuals marked Distribution Statement A (approved for public release). US government works are in the public domain, but the distribution statement is what confirms release.
- **PostgreSQL manuals:** under the PostgreSQL License.

The corpus is not committed. `corpus/manifest.toml` lists each document's URL, licence, distribution statement where relevant, SHA-256, and retrieval date. A fetch script downloads it and refuses any file whose hash doesn't match.

**Applicability.** Each document records what it applies to: equipment model, manual revision, and publication date for manuals; major version for the PostgreSQL manuals. Version-specific eval cases depend on it.

**Lineage.** Every passage traces to a document ID, document version, and content hash. Every answer traces to its passages, and every run records the model digest, prompt version, and retrieval arm. Given a run ID, the exact inputs behind an answer can be named.

**Models.** The licence registry and digest pinning are in the [model spec](../design/models.md#model-registry-licences-and-pinning). A model with no recorded licence can't be used. Python dependencies are covered by [ADR 0022](0022-licences-code-scanning-coverage.md).

**Private data.** Sets built from the owner's files live in git-ignored `evals/private/` and are reported only as aggregates ([ADR 0017](0017-eval-first.md)). Nothing derived from private files (passages, embeddings, traces) is committed.

## Consequences

- Corpus setup is one script, with no binary files in Git.
- Each corpus document needs a manifest entry with its licence before it can be used.
- A wrong manifest entry is a licence risk, so manifest changes are reviewed like code.

## Revisit when

A source with different licence terms is added, documents come from systems other than local folders (M7), or classification needs more than three levels.

## Amendment, 2026-12-26

**The public corpus is NIST's security guides and the PostgreSQL 18 and 19 manuals.** This replaces the equipment manuals. Where this section and the text above disagree, this section wins.

**Why.** The owner writes and checks every eval case, including 60 held-out ones, and can judge an answer about access control far better than one about machinery. The guides suit readers in any industry. They still test what the equipment manuals were chosen for: long PDFs, exact identifiers such as `AC-2`, and questions whose answer depends on the revision.

**Which guides.** SP 800-53 first, in Revision 4 (2015) and Revision 5 (2020). The manifest fixes the full list when the corpus is built in M1.6. SP 800-53 states that it is not subject to copyright in the United States and asks for attribution. Each guide's own notice is checked and recorded before it is added, and figures or text credited to others are left out of anything committed.

**Applicability.** For the guides: publication number, revision, and publication date.

**What this costs.** Both sources are now about software and security, so the corpus is less varied, and it has fewer diagrams and scanned pages than equipment manuals. If that hides weaknesses in PDF extraction, a third source is added; FAA handbooks are the first candidate.
