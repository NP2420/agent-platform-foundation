# Step 5: reading lecture slides, and grading the answers fairly

What the fifth [build step](../project/roadmap.md#build-order) made, and what it taught. It follows [step 4](step-4-the-agent-loop.md). Until here the tool read only Markdown, about this repository. Now it reads PDF and PowerPoint, and is measured on 90 questions about twelve real lectures.

## What happens to a slide

1. **Read.** Each file type has its own reader, and every reader returns the same thing: pages of text. The rest of the program can't tell a PDF from a PowerPoint.
2. **Cut into passages.** A page or a slide is one passage. A long page is cut into several, all with the same page number.
3. **Search, answer, and check quotes,** exactly as before.

Nothing is saved between questions. The files are read again each time, a few seconds for twelve lectures. Saved text, a database, and a search index can each come later, when something is too slow without them.

## Did it work?

It passes 65 of 90 questions on lectures. By a fresh AI's reading, with the owner settling 5 close calls, 77 answers are good. The [research log](../research/research-log.md#2026-12-30-step-5s-measurements-on-lecture-slides) has every number.

| Question | Answer |
|---|---|
| Would perfect search help? | Yes, the score: 71 of 90. Hardly the answers: a judge calls 79 right today and 80 with the right pages |
| Does another kind of search win? | Not by the rule. Keyword and meaning together found every page for 77 of 80, against 73, and the rule needed 5 more. A model that reorders the pages also reached 77 |
| Is a picture of a page better than its text? | For charts, yes: 12 of 18, against 5. For the rest, no |
| What goes wrong most? | It goes along with a question that is false or can't be answered: 7 of the 13 bad answers |

**The number to bring down is 11:** the bad answers that came with no warning.

## Concepts

- **"Has text" and "says what the page shows" are different things.** A chart becomes loose axis numbers. A slide that crosses out three claims reads as if they were true. One lecture's PDF says "Eirst" for "first".
- **Run risky code somewhere it can fail.** A damaged PDF can crash the library that reads it, and no `try` catches that. So the reader is a separate process with limits on time and memory. If it dies, the program reports the file and goes on. That protects against accidents. It isn't a sandbox against an attacker.
- **A score is a program too, and it has bugs.** Matching words passed "random forests lower variance and bias", because "variance" was enough. It also called right answers wrong when they used other words.
- **Three questions need three checks:** is the answer right, does the evidence support it, and did it admit what it doesn't know? One pass mark hides which one failed.
- **A judge has to pass a test first.** An AI that grades answers is another model that can be wrong. Ours graded answers whose marks were already known, against a rule written before it ran.
- **Measure the ceiling before building.** Give the model the right pages by hand. If the score hardly moves, no search engine can help, however clever.

## Decisions and why

| Decision | What else we could have done | What tipped it |
|---|---|---|
| One page is one passage | Cut every so many words, or by headings | A page number is something you can open and check. Slides rarely have headings a program can trust |
| Our own reader for PowerPoint text | python-pptx alone | It skips every text box that holds an equation |
| No reading of text inside pictures | OCR, or a model that sees | Measured first. Pictures win on charts, but this model misreads some with confidence, and search can't find a page that has no text |
| "Unsupported" is its own group | Count it as wrong, or as right | The owner marked all five of the first ones right, but only reading can tell |
| AI marks, labelled as AI | The owner marks everything | It took hours. A fresh AI passed the same test on the owner's marks |
| Keyword search stays | Merge it with search by meaning | It gained 4 questions, and the rule written beforehand needed 5. It would also need a second model and a saved index |

## Mistakes and surprises

- **A prompt that was too long lost its middle, silently.** Ollama cut it and answered anyway. Now it refuses. The model's limit was known, but nothing checked it.
- **The questions were worse than the tool.** A second reader changed 42 of 96. All nine questions that assume something false accepted an answer that went along with it.
- **Maths letters aren't letters.** Slides write 𝑥 with a different character from x, so a perfect quote failed. The check now treats them as the same, but leaves 10² alone, because turning it into 102 would be worse.
- **A better score that wasn't better.** Asking the model for its evidence after the answer raised the score from 65 to 75. A blind reader then found those quotes no better, with more than four times as many stray ones. The score only asks whether a quote is from the right page. Once a measure becomes the target, it stops measuring well (Goodhart's law).
- **The model corrects typos.** The slide says "misclasssified". The model quoted "misclassified", and the word-for-word check called it unverified.

## How it would differ at a company

- Documents would be read once, when they arrive, by a background job, and the result saved. That job, its retries, and its failures would be a system of their own.
- Page layout would be read by a tool made for it, or by a model that sees the page, and the cost per page would be watched.
- Judges would be checked again all the time against fresh human marks. Ours was tested once, on 71 answers.
- Questions would come from what real people ask.

## Open questions

- Do quotes support the claims next to them? Code only knows that the words exist.
- How would the scores look on lectures nobody has used for testing? The held-out exam in step 6 answers that.
- When is reading every file for every question too slow? A folder of a hundred lectures would show it.
