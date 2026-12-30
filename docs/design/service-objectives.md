# Service Objectives

**Status:** Accepted 2026-12-28, from the milestone 1 dev set on one laptop. Reviewed when the set, the hardware, or the default model changes.

What the default way of answering must never fall below, measured on the 40 dev cases:

| Measure | Objective | Today (`qwen3:4b-q4_K_M`, 6 passages) |
|---|---|---|
| Passed | At least 29 of 40 | 29 |
| Wrong with no warning | At most 4 of 40 | 4 |
| Declined, when the documents hold no answer | 9 of 9 | 9 |
| Median time | At most 10 s | 4.3 s |
| Longest time | At most 60 s | 24.8 s, which includes loading the model |

"Wrong with no warning" counts two groups of the eval report together, misled and unsupported. Unsupported answers are [usually right, but not always](../research/research-log.md#2026-12-30-answers-with-a-weak-quote), and only reading them can tell.

People lose focus after [about 10 seconds](https://www.nngroup.com/articles/response-times-3-important-limits/). The longest time follows the rule for [budgets](runtime.md#budgets), about twice what is measured now, with room for one more question to the model.

These are floors, not proof of an improvement. A new default also has to win a paired comparison ([ADR 0017](../adr/0017-eval-first.md)).

## When the agent loop becomes the default

Written before its first scored run. All of these must hold in each of three runs:

- It passes the one-sided exact McNemar test (α = 0.05) against the fixed pipeline: at least 5 cases fixed with none broken, 7 with 1, 9 with 2, or 10 with 3.
- It is wrong with no warning no more often than the pipeline.
- It meets every objective above.

The pipeline is first run once with 6 passages and once with 15, and the loop is compared with whichever passes more. If they tie, it is compared with the one that is wrong with no warning less often. Otherwise the loop could win only by showing the model more text.

If it doesn't win, the pipeline stays the default, the loop stays available as an option, and the two are compared again in step 6 on the full dev set.
