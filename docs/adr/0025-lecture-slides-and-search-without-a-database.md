# ADR 0025: Lecture Slides First, and Search Without a Database in Milestone 1

- **Status:** Accepted
- **Date:** 2026-12-29
- **Supersedes:** [ADR 0019](0019-search-architecture.md), and the corpus in [ADR 0020](0020-data-and-model-governance.md#amendment-2026-12-26)

## Context

The owner mainly wants to ask about class notes and slides: PDFs with real text, and PowerPoint files. The planned corpus, NIST guides and PostgreSQL manuals, would test other things. Slides are short, full of symbols, and often keep their meaning in a picture.

Three findings change the search plan ([sources](../research/research-log.md#2026-12-29-are-steps-5-and-6-the-right-plan)):

- **Search may not be the limit.** Given the right passages by hand, the model [did no better](../research/research-log.md#2026-12-28-how-much-could-better-search-help).
- **Reranking gave the biggest gain** in a 2026 comparison, but only with about 50 candidates.
- **One person's notes are thousands of passages.** Comparing a question with every one is exact and needs no index or server.

## Decision

**Public corpus.** Openly licensed lecture slides, as PDF and PowerPoint. The manifest and fetch script in ADR 0020 stay. Each deck's licence is checked before it is added, because a deck can contain other people's images. The first candidates are the [VU Amsterdam machine learning course](https://mlvu.github.io) (CC BY 4.0, with some slides under other terms) and [Data414 at Stellenbosch](https://www.kamperh.com/data414/) (CC BY-SA 4.0). No open PowerPoint set has been found yet, so a few files may have to be made.

**Private corpus.** The owner's own notes, read only by models on the laptop. Nothing derived from them is committed or sent anywhere.

**Extraction.** pypdfium2 for PDF, python-pptx for PowerPoint, including speaker notes. A file or page with no readable text is reported, never skipped silently. Each passage records its document, content hash, and page or slide number.

**Search sits behind a port,** as the model already does. Three ways are compared on retrieval metrics alone, with the rule written first:

1. keyword (BM25);
2. keyword and embeddings, merged by rank;
3. the better of those, with a reranker over at least 50 candidates.

Before any of them, the ceiling is measured: the model gets the right slides by hand. If that gains little, 2 and 3 aren't built.

**Storage.** Plain Python, with passages and vectors saved in one SQLite file beside the saved runs, never in the repository. PostgreSQL 18 arrives in M2.1 with the API, and the winning search moves there then, on pgvector, and pg_textsearch if it is still the best fit.

**Pictures.** The same slides are given to Qwen3.5 4B as text and as images, and compared.

**Kept from ADR 0019:** chunks follow the document's structure, about 500 tokens at most, with no overlap; whole passages are packed into a token budget, best first; an answer can cite only what was retrieved; a file about to be cited is checked again by hash.

## Alternatives

- **Keep NIST and PostgreSQL manuals.** Better for questions about versions, and for long tables. But they aren't what the tool will be used on.
- **PostgreSQL now.** It would be learned sooner, and nothing would move later. It adds a server, migrations, and Docker to a tool with one user, before it is known which search wins.
- **Docling for extraction.** It handles tables and layout better. It didn't install on Python 3.15 on 2026-12-29.
- **Contextual notes written by a model.** A hosted model can't see private notes, so the gain couldn't be used where it matters.

## Consequences

- Version-sensitive questions stay with the six we have about this repository.
- The search code is written once in Python and partly again for PostgreSQL. The port and the search tests carry over.
- The SQLite file holds text from private notes, so it gets the same protection as saved runs.
- Embedding and reranking models still need a licence and a digest ([model spec](../design/models.md#model-registry-licences-and-pinning)).
- Not yet known: how to run a reranker beside Ollama, and whether it fits in 6 GB.

## Revisit when

Searching takes more than a second, more than one process needs the index, or slides turn out not to be what the owner asks about.
