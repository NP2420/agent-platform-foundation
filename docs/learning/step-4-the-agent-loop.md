# Step 4: letting the model search again, and why it isn't the default

What the fourth [build step](../project/roadmap.md#build-order) made, and what it taught. It follows [steps 1 to 3](steps-1-to-3-cited-answers.md), where the code decided everything and the model only wrote the answer.

## What the loop does

Take "Which database do we use, and what address is Ollama at?" One search may find the database and miss the address.

1. **Search** for the question, as before.
2. **Ask the model what is missing.** It replies in a fixed shape: what is missing, whether to search again, and which words to search for.
3. **Search again** with its words, and add what is new.
4. **Stop** when it says nothing is missing, asks for the same search twice, finds nothing new, gives a reply that makes no sense, or reaches the limit.
5. **Answer and check quotes,** exactly as before.

That is the whole difference between a pipeline and an agent here: **who decides the next step.** In a pipeline, the code does. In an agent, the model does, inside limits the code sets.

## Did it help?

The rule for winning was written first: at least 5 questions fixed and none broken, no more wrong answers without a warning, and within the time limit.

| | Pipeline | Loop |
|---|---|---|
| Passed | 29 of 40 | 30 of 40 |
| Needed sections found | 26 of 31 | 30 of 31 |
| Median time | 3.2 s | 5.7 to 6.4 s |

It fixed one question and broke none, so it didn't win, and the pipeline stays the default ([results](../research/research-log.md#2026-12-28-the-agent-loop-against-the-pipeline)). `agent ask` doesn't use the loop. Only the evals can run it, ready for the next comparison.

**The surprise is in the middle row.** The loop found four more of the needed sections, and passed one more question. Finding the text and using it well are two different problems, and a better search only fixes the first.

## Concepts

- **Every loop needs a way out that the model doesn't control.** A model can ask for the same thing forever. The limits on searches and time are in our code.
- **An agent doesn't need special tool calls.** Models have a built-in way to ask for a tool. With it, our small model almost never searched again. Asked to fill in a small form instead, it found missing sections for 4 of the 5 questions that had some ([trial](../research/research-log.md#2026-12-28-can-the-local-model-search-again)).
- **A limit has to be able to interrupt.** The 60-second limit works while the program is waiting for the model. It can't stop our own code in the middle of a calculation. A heading with 4,000 spaces kept one text pattern busy for 74 seconds, and the limit just waited. The fix was a better pattern, not a shorter limit.
- **Stopping is an outcome too.** Ctrl+C is saved as "cancelled", so stopping on purpose never looks like a crash.
- **Save what made the answer.** The name `qwen3:4b` can point to a different model next month. Each run now saves the model's exact fingerprint, Ollama's version, and the settings.

## Security: what a document can do to us

Anyone who can put a file in the folder can write to the model. That is called prompt injection, and no filter makes it safe. So the question isn't "can the model be fooled?" but "what can a fooled model do?"

- **One of four planted attacks worked.** A note in a document said the pressure limit was 999 bar. The model gave the real 350 bar, then called 999 bar the correct one. Quote checking doesn't help here, and neither would permission checks, because the attack only changes words.
- **What limits the damage is what the program can do:** read one folder, talk to one address, and nothing else.
- **Check the thing you opened, not its name.** We checked a path, then opened it. In between, the file could be swapped for a link to another file. With a second program swapping it constantly, that leaked an outside file in 396 of 3,000 tries. The first fix checked again and still leaked 6. The one that works opens the file first, then asks Linux where the open file really is: 0 of 20,000. This kind of bug has a name: time of check to time of use.

## Decisions and why

| Decision | What else we could have done | What tipped it |
|---|---|---|
| Keep the pipeline as the default | Switch to the agent | One question fixed can be luck, and it takes about twice as long |
| No tool that opens whole files | Build it, with permission checks and risk tiers | It could fix at most 2 of 11 failures ([the count](../research/research-log.md#2026-12-28-would-opening-whole-files-help)) |
| No second model checking answers | Show a warning from a small checker | None of the three passed the rule. The best one caught 2 of 4 wrong answers, and the rule needed 3 |
| Keep Qwen3 4B | Move to the 8B | It passed 31, against 29, but was wrong with no warning 8 times, against 4 |

Four ideas, and none adopted. That isn't a wasted step: each would have added something to run, explain, and keep working, and the measurements said it wasn't worth it yet.

## Mistakes and surprises

- **A rule can feel wrong once you see the result.** One checker would have passed if its cut-off were 80% and not 50%. That was seen only afterwards, so it counts as an idea to test, not as a pass.
- **The test itself can be broken.** Two checker models were shown passages without their numbers, though some answers mention a number. One false warning came from that.
- **"Caught" can mean nothing.** Breaking the code on purpose is a good way to test the tests, but only if they pass beforehand. Some were already failing, so everything looked caught.
- **An average can hide an attack.** One answer in a hundred that trusts a planted note hardly changes a score. So attacks have their own set of questions and their own check.

## How it would differ at a company

- Attack cases would be written by people trying hard to win, and added to all the time. Four show that a problem exists, not how big it is.
- Every tool the model can call would go through one gate that decides and records. We need that once a tool can change something, in milestone 4.
- The agent and the pipeline might both stay, with easy questions going to the cheap one.

## Open questions

- If search were perfect, how many more questions would pass? Measured afterwards: [none on balance](../research/research-log.md#2026-12-28-how-much-could-better-search-help), on these questions.
- Would the loop help more on longer documents, or with a bigger model? Compared again in step 6.
- How do you stop an attack that only changes words? Showing the source helps a careful reader, and nothing here helps a hurried one.
