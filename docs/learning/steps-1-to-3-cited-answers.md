# Steps 1 to 3: a cited answer, a score, and a record

What the first three [build steps](../project/roadmap.md#build-order) made, and what they taught. By the end, `agent ask` answers a question with checked quotes, one command scores it on 40 questions, and `agent show` prints what happened in a saved run.

## How one question is answered

Take "What is the pressure limit?"

1. **Search.** Every Markdown file is split into passages, one per section. BM25, a keyword formula, scores each passage. Rare words count for more, and repeating a word helps less each time.
2. **Choose.** The best six passages go to the model.
3. **Ask.** The model must reply in a fixed shape: did it find an answer, what is the answer, and which quotes back it up.
4. **Check.** Ordinary code looks for each quote in the passage it cites. If the words are in exactly one other passage, the number is corrected.
5. **Say how sure we are.** If every quote is real, the answer is shown. If not, it is marked `UNVERIFIED`. The model can also decline.
6. **Record.** Each stage is saved as it happens, so a bad answer can be looked at later.

This is a pipeline, not an agent. The code decides every step, and the model only writes. In step 4, the model starts deciding what to search for.

## Concepts

- **Check with code what code can check.** Models copy words well and passage numbers badly, so the words decide.
- **A real quote is not proof.** The check shows that a quote exists. It doesn't show that it supports the answer. In the latest run, 4 of the 40 answers were marked wrong and carried no warning.
- **Measure before improving.** Without the 40 questions, every change would be judged by a few examples that happened to look good.
- **Record events, then work out the state.** A run saves what happened, in order. `replay` reads the events and works out how the run ended. Two separate records could disagree. One list of events can't disagree with itself.
- **Some moves are illegal.** A finished run can't start again. The allowed moves are written down in one table, so anything else is an error and not a strange state.

## Decisions and why

| Decision | What else we could have done | What tipped it |
|---|---|---|
| Build a working answer first | Finish the full design first | A throwaway script showed failures nobody had guessed ([first run](../research/2026-12-21-first-end-to-end-run.md)) |
| Check quotes | Check only that the cited passage exists | 4 of 12 cited answers pointed at the wrong passage, and the simpler check caught none |
| Keyword search first | Start with embeddings | It needs no extra model or database, and it finds the right sections for 26 of 31 questions. Embeddings get compared with it in step 5 |
| Write the pass rule before the run | Look at the score, then decide | It's easy to find a reason to keep a change you like |
| Save runs to local files | Wait for PostgreSQL | One person and one program. The files were enough ([ADR 0024](../adr/0024-run-history.md#amendment-2026-12-27)) |

**The rule in action.** Qwen3.5 4B passed 31 of 40, against 27 for the model we use. It fixed 5 questions and broke 1. The rule, written beforehand, needed 7 fixed, because a result like 5 to 1 can happen by luck. So it wasn't adopted. On 52 questions, after our own fixes had helped the model we use, it [fixed 5 and broke 4](../research/research-log.md#2026-12-28-is-a-newer-model-of-the-same-size-better). Its next test is a different one, reading slides as images.

## What moved the score

| Change | Passed | How sure |
|---|---|---|
| Ask for one exact quote per fact | 24 to 27 of 40 | 3 fixed, none broken, the same in three runs |
| Correct a quote's passage number | 27 to 29 of 40 | 2 fixed, none broken, one run |

The first two scores are from the older version of the questions. After 12 of the 40 were fixed, the same prompt still passed 27.

40 questions is a small test. At 29 of 40, the true rate could be anywhere from 57% to 84%. That is why single questions get read, and not only the total.

## Mistakes and surprises

- **The answer key had faults too.** Checking all 40 questions by hand led to 12 fixes. None of the expected answers changed, but some listed sources didn't prove them.
- **Old documents are still convincing.** Asked which type checker decides, a model quoted a real decision that a later one had replaced. Passages now carry their document's status.
- **Tests only catch what someone thought of.** Every deliberate mistake was caught, and fresh reviewers still found bugs, because nobody had written those cases.
- **"40 C" passed as a quote of "-40 C".** The check compared words and dropped the minus sign. In a manual, that could be dangerous.
- **"Works on my machine" is real.** Four tests passed on the laptop and failed on GitHub, because GitHub prints errors in colour.

## How it would differ at a company

- The questions would come from real users. All 40 here were written for the test.
- Several people would mark the answers, and their disagreements would be measured.
- Runs would go to a database with access rules, and a dashboard would watch time, cost, and quality.
- With thousands of documents, keyword search alone would miss more. The usual next step is to combine it with embeddings, then reorder the results.

## Open questions

- Can a second, small model catch an answer whose quotes are real but don't support it? Tested in M1.9.
- Does letting the model search again help, or only cost time? Of the 11 questions that fail, search missed the right section in 5. Answered in [step 4](step-4-the-agent-loop.md): it finds more, but the score hardly moves.
- How well does this work on questions from someone who needs the answer?
