# Agent Platform

Ask a question about your own documents and get an answer with quotes you can check. It runs on your machine, with a local model.

Every quote is looked up in the passage it cites. If the words are in exactly one other passage the model was shown, the citation is corrected. If they can't be placed, the answer is marked `UNVERIFIED`. If the documents don't hold the answer, it's meant to say so.

## What works today

- Questions over a folder of Markdown files, from the command line.
- Keyword search, a local model through Ollama, and a check on every quote.
- A 40-question test set whose expected answers were checked by hand. The current default passes 29 of 40, and 4 are wrong with no warning ([report](evals/results/20261227T065812Z_repo-docs_qwen3-4b-q4_K_M.md)).
- A tool that compares two runs question by question. Whether a change stays is decided by a rule written before the run.
- A saved record of every run, in `.data/runs/` under the folder you run it from: what happened and when, and the question and answer. `agent show` prints one, with where the time went.

It isn't an agent yet: it always searches once, then answers. The next big step is an agent loop that decides what to search for. PostgreSQL, tracing, user accounts, and write access are designed but not built. The [roadmap](docs/project/roadmap.md#status) has the order and the current status.

## Try it

With [Ollama](https://ollama.com) running and `qwen3:4b-q4_K_M` pulled, ask about the documents in a folder (by default, this repository's `docs/`):

```bash
uv run agent ask "Which type checker is authoritative?"
```

The question, the answer, and the passages it came from are saved as plain text, and deleted the first time you ask something after 90 days. Add `--no-save` to keep nothing.

To see the newest saved run again, with the passages the model was given and the time each stage took:

```bash
uv run agent show
```

```mermaid
flowchart LR
    Q[Question] --> S[Keyword search]
    D[(Markdown files)] --> S
    S -->|best 6 passages| M[Local model]
    M -->|answer and quotes| C{Is every quote in<br/>the passage it cites?}
    M -->|not in the passages| N[Declines]
    C -->|yes| A[Cited answer]
    C -->|no| U[Answer marked UNVERIFIED]
```

## Documentation

The [docs index](docs/README.md) gives a reading order. The [charter](docs/project/charter.md) says why the project exists, and the [decision records](docs/adr/README.md) say why it's built this way.

## Development

Requires [uv](https://docs.astral.sh/uv/) 0.13.x. Work in a clone on the WSL Linux filesystem, not `/mnt/c` ([why](docs/research/2026-11-25-environment-baseline.md)).

```bash
uv sync
uv run pytest
```

The full local checks, branch and commit rules, and what never gets committed are in [CONTRIBUTING.md](CONTRIBUTING.md). AI assistants follow [AGENTS.md](AGENTS.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## Licence

[Apache-2.0](LICENSE).
