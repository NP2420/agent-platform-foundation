# Agent Platform

Ask a question about your own documents and get an answer with quotes you can check. It runs on your own computer, with a small local model.

AI answers often sound right when they're wrong. So code, not the model, looks up every quote in the passage it cites. If one can't be found, the answer is marked `UNVERIFIED`. If the documents don't hold the answer, it's meant to say so.

This question assumes something false, and the answer corrects it:

```text
$ uv run agent ask "Which separate vector store do we run next to PostgreSQL?"
  We do not run a separate vector store next to PostgreSQL. The decision states that one database is used, with no separate vector store, as per [ADR 0007](0007-postgresql-system-of-record.md).

QUOTES
  [1] adr/0019-search-architecture.md > Decision
      "One database; no separate vector store ([ADR 0007](0007-postgresql-system-of-record.md))."
      Document status: Superseded by [ADR 0025](0025-lecture-slides-and-search-without-a-database.md)
```

## Try it

You need Linux, or WSL on Windows, with [uv](https://docs.astral.sh/uv/) 0.13.x and [Ollama](https://ollama.com) running. It won't run on a Mac yet. The model uses about 4 GB of graphics memory.

```bash
git clone https://github.com/NP2420/agent-platform-foundation.git
cd agent-platform-foundation
ollama pull qwen3:4b-q4_K_M
uv run agent ask "Which type checker is authoritative?"
```

That asks about this repository's `docs/`. Add `--docs FOLDER` for your own Markdown, PDF, and PowerPoint files. Pictures and charts aren't read, nor are notes typed on top of a PDF page. To see the newest run again, with its passages and timings:

```bash
uv run agent show
```

Runs are saved as plain text in `.data/runs/`, under the folder you run it from. The question, answer, and passages are deleted the first time you ask something after 90 days. Add `--no-save` to keep nothing.

## How it works

Keyword search picks up to six passages from your files, a local model drafts an answer from them, and code checks every quote before you see it. Every run is saved: what the model was given, what it said, the exact model and settings, and where the time went. The [architecture](docs/design/architecture.md) shows the parts and what comes later.

## How good is it?

It passes **36 of 52** test questions with a 4-billion-parameter model on a laptop. **8 are wrong with no warning,** and that is the number that matters most ([report](evals/results/20261229T042646Z_repo-docs_qwen3-4b-q4_K_M.md)).

- **Its weakest spot is a question that assumes something false.** It passes 4 of those 13.
- **Real quotes don't make an answer right.** The check proves the words are in the document, not that they support the answer.
- **A document can mislead it.** Of four documents with planted instructions, two have fooled it at least once ([first](docs/research/research-log.md#2026-12-28-the-agent-loop-against-the-pipeline), [second](docs/research/research-log.md#2026-12-28-a-third-choice-on-the-answer-form)). The tool can only read files, which limits the damage.
- **The questions were written for the test,** about this repository's own docs. Nobody has relied on it for real work yet.

## What's next

Fixing what fails most on lectures, trying bigger models, and an exam of questions nobody has used. The [roadmap](docs/project/roadmap.md#status) has the order and the current status.

## What didn't earn its place

Each change is judged by a rule written before the run, usually an exact McNemar test on the same questions. These looked promising and weren't adopted:

| Tried | Result |
|---|---|
| [An agent loop that can search again](docs/research/research-log.md#2026-12-28-the-agent-loop-against-the-pipeline) | 30 of 40, against 29, and about twice as slow |
| [A model twice the size](docs/research/research-log.md#2026-12-28-a-bigger-local-model) | 31 of 40, against 29, but wrong with no warning 8 times, against 4 |
| [A newer model of the same size](docs/research/research-log.md#2026-12-28-is-a-newer-model-of-the-same-size-better) | 37 of 52, against 36: 5 fixed and 4 broken |
| [A new answer form for false assumptions](docs/research/research-log.md#2026-12-28-a-third-choice-on-the-answer-form) | 30 of 52, against 35 |
| [A second model that checks answers](docs/research/research-log.md#2026-12-28-can-a-small-model-spot-the-wrong-answers) | None of three was both accurate and fast enough |

<<<<<<< ours
## What's next

Measuring how well it answers from lecture slides, then comparing three kinds of search on them ([why](docs/adr/0025-lecture-slides-and-search-without-a-database.md)). The [roadmap](docs/project/roadmap.md#status) has the order and the current status.

## Try it

You need [uv](https://docs.astral.sh/uv/) 0.13.x and [Ollama](https://ollama.com) running. The model uses about 4 GB of graphics memory.

```bash
ollama pull qwen3:4b-q4_K_M
uv run agent ask "Which type checker is authoritative?"
```

That asks about this repository's `docs/`. Add `--docs FOLDER` for your own Markdown, PDF, and PowerPoint files. Pictures and charts aren't read, nor are notes typed on top of a PDF page. To see the newest run again, with its passages and timings:

```bash
uv run agent show
```

Runs are saved as plain text in `.data/runs/`, under the folder you run it from. The question, answer, and passages are deleted the first time you ask something after 90 days. Add `--no-save` to keep nothing.

=======
>>>>>>> theirs
## Documentation

The [docs index](docs/README.md) gives a reading order. The [charter](docs/project/charter.md) says why the project exists, and the [decision records](docs/adr/README.md) say why it's built this way.

## Development

Work in a clone on the WSL Linux filesystem, not `/mnt/c` ([why](docs/research/2026-11-25-environment-baseline.md)).

```bash
uv sync
uv run pytest
```

The full local checks, branch and commit rules, and what never gets committed are in [CONTRIBUTING.md](CONTRIBUTING.md). AI assistants follow [AGENTS.md](AGENTS.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## Licence

[Apache-2.0](LICENSE).
