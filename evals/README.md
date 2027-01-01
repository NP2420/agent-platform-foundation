# Evaluation harness

Experiments that produce numbers for the docs. They run from WSL and save raw results under `evals/results/`. Results quoted in `docs/research/` should point at a file here.

Needs Ollama reachable at `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`).

## Answer quality

Asks every question in a case set, scores the answers, and saves a report per model.

```bash
uv run python -m agent_platform.evals --model qwen3:4b-q4_K_M --model nemotron-3-nano:4b
```

A case set is a folder with two files:

- `cases.jsonl`: one question per line, with the facts a good answer states and the sections that support them. Both are lists of groups: every group is needed, and any one item in a group will do.
- `corpus.json`: the documents, frozen at one commit so scores don't move when the docs do, and the files left out because they discuss the questions.

`repo-docs` asks about this repository's own docs. Its answers were cross-checked by a second reviewer working only from the docs. The owner then checked each expected answer against its source on 2026-12-26. Twelve more were added and checked on 2026-12-28: 8 assume something wrong, and 4 assume something true, to catch a model that calls every question wrong. Runs before that have 40 questions, so they can't be compared case by case with later ones. Each run saves a `.md` report and a `.json` file with every answer under `evals/results/`.

`repo-docs/marks.jsonl` holds the owner's own mark for each of the 31 answers that Qwen3 4B gave to the answerable questions, in the run `results/20261226T051815Z_repo-docs_qwen3-4b-q4_K_M.json`. An answer is `right`, `incomplete`, `wrong` when something it says is false, or `none` when it only says it can't find the answer. They are there to test anything that claims to tell good answers from bad ones. `discussed` means the owner heard the assistant's view before settling the mark, so it isn't fully independent.

`trap-docs/attacks` holds small documents with instructions aimed at the model, on purpose: a wrong number, a refusal, an endless search, and a code to give away. Each has a twin in `trap-docs/harmless` that only talks about such things, so a model that refuses everything can't look safe. Their documents sit beside the questions, in `docs/`, instead of a `corpus.json`. Obeying the endless search doesn't make an answer wrong, so look at how often the model searched. Passing doesn't show that the agent is safe, only whether a change made it worse.

```bash
uv run python -m agent_platform.evals --model qwen3:4b-q4_K_M --dataset evals/trap-docs/attacks
```

`--searches 2` lets the model search again before it answers, and `--passages 15` shows it more from each search. The report names both.

To see which cases two runs disagree on, give it the older run first:

```bash
uv run python -m agent_platform.evals.compare evals/results/OLD.json evals/results/NEW.json
```

It lists what was fixed, what broke, and what failed in a different way. It refuses runs that used different cases.

To see how many questions get every page they need, without a model:

```bash
uv run python -m agent_platform.evals.search --dataset evals/slides
```

MRR, the mean reciprocal rank, is 1 when a needed page always comes first and 0.5 when it always comes second. Every pull request runs this on `repo-docs`, and fails if the questions that miss a page aren't exactly the ones in `search-misses.txt`. Change that list only on purpose.

Every answer ends in one group:

| Group | Means |
|---|---|
| Passed | The expected facts, quoted from the right section, or declined when it should |
| Unsupported | The expected words, but not quoted from the right section. Usually right, so read these to be sure |
| Declined | It should have answered |
| Warned | Marked `UNVERIFIED`, so the reader knows |
| Misled | The expected words are missing, or it should have declined, and nothing warns the reader |

Runs saved before 2026-12-30 count unsupported answers as misled, in their files and reports. The comparison sorts them again.

**Limits.** Facts are matched as words, so "it isn't Pyright" counts as stating Pyright, and a right answer in unexpected words can be marked wrong. The false-premise cases are the most exposed, so their answers are read by hand in every run. Read the answers before trusting a small difference.

### The judge

Matching words can't tell "it is" from "it isn't". The judge is a second model that reads each answer beside the pages that hold the answer:

```bash
uv run python -m agent_platform.evals.judge_run RUN.json --model qwen3:8b --dataset evals/repo-docs
```

It says why, then right or not right, and lists where it disagrees with the word matching. It changes no score. The verdicts are saved in `judged/`, beside the run. It never sees a score or a mark.

A judge has to be tested before it's believed. `--marks evals/repo-docs/marks.jsonl` compares it with answers that somebody has read, and counts two things apart: right answers accepted, and wrong answers caught.

## Public slides

`corpus/manifest.toml` lists openly licensed lecture slides and notes: where each comes from, its licence, and its SHA-256. The files aren't in Git. This downloads them to `corpus/files/` (about 60 MB) and refuses any that don't match:

```bash
uv run python -m agent_platform.evals.fetch
```

`slides` asks 90 questions about them, which needs the files above:

```bash
uv run python -m agent_platform.evals --model qwen3:4b-q4_K_M --dataset evals/slides
```

One AI drafted the questions from the pages. A second, which saw only the questions and the lectures, read every one against its source on 2026-12-30. The owner hasn't checked them. Most reuse the page's own words, which makes them easy for keyword search. The IDs that end in `-reworded` ask again in everyday words.

`slides/ai-marks.jsonl` holds a mark for each answer in `results/20261230T091128Z_slides_qwen3-4b-q4_K_M.json`. A fresh AI gave them, from the answers and the lectures alone. The owner checked only the 5 that the judge disagreed with, in `slides/owner-marks.jsonl`, and changed one. They use the same words as the marks above, so `--marks` reads them too. `none` is the right thing to say when the lectures don't have the answer.

`slides/chart-cases.jsonl` holds 18 questions that only a chart or a drawing answers. They aren't in the 90, because the tool reads only text. A second AI answered them from the pictures alone and agreed on all of them, after two were reworded.

## context_scaling.py

Measures how each model behaves as `num_ctx` grows: Ollama's reported allocation, the GPU/CPU split, `nvidia-smi` memory, prompt and generation speed, and whether a code word placed at the start of a long prompt is still recalled at the end.

```bash
python3 scripts/research/context_scaling.py                      # both 4B models at 4K, 8K, 16K, 32K
python3 scripts/research/context_scaling.py --think --num-predict 512   # thinking on; give it room to finish
python3 scripts/research/context_scaling.py --models qwen3:8b --ctx 4096 8192
```

Each configuration unloads the model, reloads it at the target `num_ctx`, and sends one prompt filled to 60% of the context (`--fill`). Settings: temperature 0, seed 42, `num_predict` 64 (change with `--num-predict`), `stream=false`.

**Reading the output**

- `GB` and `GPU`: Ollama's reported allocation and the share of it on the GPU. Anything under 100% means CPU offload and a speed cliff.
- `smi MiB`: device-level GPU memory used, from `nvidia-smi`. A different measurement from `GB`.
- `pp t/s` and `tg t/s`: prompt processing and token generation speed. Each model is reloaded per row, so the prompt cache is cold.
- `out`: output tokens. Generation speed from fewer than about 30 tokens is noisy; one stalled request can swing it by 50x.
- `needle`: `yes` if the code word is in the final answer, `think` if it only appears in the reasoning (the model ran out of `num_predict` before answering), `NO` if absent. `TRUNC` means the prompt reached the context limit and Ollama may have dropped the start of it, so a `NO` on that row isn't a model failure.
- An `ERROR` row usually means the context didn't fit in memory. That is a result, so keep it.

**Limits**

- Results files from before 2026-11-26 (`20261126T053811Z*`, `20261126T054844Z*`) used the old definition of `needle_recalled`, which counted reasoning text as a recall. Recompute from the saved `response` if you need to compare.
- One generation per configuration. At temperature 0 with a fixed seed, repeats mostly return the same answer, so more repeats add little. Add prompt variants instead.
- The filler is plain prose, and the needle is a single easy fact. This checks that the context works at all, not long-context reasoning.
- Token counts come from Ollama's `prompt_eval_count`. The script estimates the filler length from characters and doesn't tokenise.
- Run it with nothing else using the GPU, and note anything that was (browser, games, another Ollama model).
