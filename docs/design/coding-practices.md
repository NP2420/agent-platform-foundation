# Coding Practices

What good code means in this repository, why each rule exists, and where it comes from. The order inside a group doesn't matter. When two rules pull against each other, the design says which won and why.

If a tool can check a rule, a tool does. Each rule names its check, and a check marked planned isn't there yet. A rule that never catches anything gets deleted.

## Before writing

**Show the design before the code.** Before writing, show what it will do, the main names and shapes, a sample of the output, and what will be tested.

- Why: a plan costs minutes to change. Finished code costs hours, and people are reluctant to throw it away.
- Check: the owner approves the design before any code.
- Sources: [Design docs at Google](https://www.industrialempathy.com/posts/design-docs-at-google/).

**One idea per change.** Each pull request does one thing. Above about 300 changed lines, split it.

- Why: a reviewer can hold one idea in their head. Long mixed changes are where mistakes slip past.
- Check: the hand-over script stops above 300 lines.
- Sources: [Small changes](https://google.github.io/eng-practices/review/developer/small-cls.html), [Working in small batches](https://dora.dev/capabilities/working-in-small-batches/).

**Build what's needed now.** Solve today's problem. Write down tomorrow's, with the event that would make it real.

- Why: a guess about the future is often wrong, and you pay for it every time you read past it.
- Check: every "later" names the event that would trigger it.
- Sources: [Yagni](https://martinfowler.com/bliki/Yagni.html), [What to look for in a review](https://google.github.io/eng-practices/review/reviewer/looking-for.html).

## The shape of the code

**Split by reason to change.** Things that change for the same reason live together. Things that change for different reasons live apart.

- Why: then a request touches one file, not five, and you know which one.
- Check: asked at the design: what would make this change?
- Sources: [On the Criteria To Be Used in Decomposing Systems into Modules](https://www.cse.sc.edu/~mgv/csce590f20/ParnasCriteria.pdf), [The Single Responsibility Principle](https://blog.cleancoder.com/uncle-bob/2014/05/08/SingleReponsibilityPrinciple.html), [Hexagonal architecture](https://alistair.cockburn.us/hexagonal-architecture/), [Anti-corruption layer](https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer).

**One fact, one place.** If two pieces of code must always change together, make them one. If they only look alike, leave them.

- Why: someone changes one copy and misses the other. A study of real systems found this happening often, and causing bugs.
- Check: asked in review: must these always match?
- Sources: [The Pragmatic Programmer, the DRY chapter](https://media.pragprog.com/titles/tpp20/dry.pdf), [Do Code Clones Matter?](https://arxiv.org/abs/1701.05472), [The Wrong Abstraction](https://sandimetz.com/blog/2016/1/20/the-wrong-abstraction).

**Check input where it enters.** Anything typed, loaded or received is checked once at the door and turned into a trusted type.

- Why: otherwise every function has to wonder, and one of them will forget.
- Check: Pyright, for every value that arrives as its own type.
- Sources: [Parse, don't validate](https://lexi-lambda.github.io/blog/2019/11/05/parse-don-t-validate/), [Input validation cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html).

## When things go wrong

**Never hide a failure.** Catch the errors you expect and explain them. Record the ones you don't, and pass them on. Never report something that isn't true.

- Why: most serious failures in one study began with an error the program had noticed and then handled badly.
- Check: Ruff for errors caught and dropped (`S110`, `BLE`), though not through `contextlib.suppress`. In review: is what the person sees true?
- Sources: [Simple Testing Can Prevent Most Critical Failures](https://www.usenix.org/conference/osdi14/technical-sessions/presentation/yuan), [Errors and exceptions](https://docs.python.org/3/tutorial/errors.html), [Command Line Interface Guidelines](https://clig.dev/).

**Keep what's safe, safe.** One bad item must not stop the rest. New data must not destroy old data until it's completely written.

- Why: disks fill, laptops sleep and programs get killed, usually at the worst moment.
- Check: tests that fill the disk, block a file, or stop halfway.
- Sources: [os.replace](https://docs.python.org/3/library/os.html#os.replace), [Handling errors in a batch](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html).

## Proving it works

**Test what it does, then break it.** Test behaviour through the real door, using real parts where possible. Then check that the tests fail when the code is wrong.

- Why: a test that can't fail only looks like safety.
- Check: in review: what if this line is wrong, and what case is missing?
- Sources: [Software Engineering at Google, chapter 12: unit tests](https://abseil.io/resources/swe-book/html/ch12.html), [Software Engineering at Google, chapter 13: stand-ins](https://abseil.io/resources/swe-book/html/ch13.html), [Does mutation testing improve testing practices?](https://arxiv.org/abs/2103.07189), [Are Mutants a Valid Substitute for Real Faults?](https://homes.cs.washington.edu/~mernst/pubs/mutation-effectiveness-fse2014.pdf).

**A second reader who starts fresh.** Someone who hasn't heard the reasoning reads every code change before you do.

- Why: the writer sees what they meant. A fresh reader sees what's there.
- Check: a review by someone who hasn't seen the reasoning, before the owner's.
- Sources: [Software Engineering at Google, chapter 9: code review](https://abseil.io/resources/swe-book/html/ch09.html), [Best practices for Claude Code](https://code.claude.com/docs/en/best-practices).

**Let tools enforce the rules.** If a machine can check it, a machine does. Written rules are for judgement.

- Why: people and assistants both forget. A check that runs every time doesn't.
- Check: continuous integration, with a coverage gate on `domain`.
- Sources: [Software Engineering at Google, chapter 8: rules](https://abseil.io/resources/swe-book/html/ch08.html), [Best practices for Claude Code](https://code.claude.com/docs/en/best-practices), [AI IDEs or Autonomous Agents?](https://arxiv.org/abs/2601.13597).

## Extra for AI systems

**Measure, with the rule written first.** For anything that changes answers: decide what would count as better, then run it, then read what changed.

- Why: with 40 questions, luck looks like progress. A rule written afterwards tends to fit the result.
- Check: the comparison tool, and the rule in the pull request.
- Sources: [Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents), [Rules of Machine Learning](https://developers.google.com/machine-learning/guides/rules-of-ml).

**Record enough to explain any answer.** Save what went in, what came out, and the exact version of everything in between.

- Why: a model may never give the same answer twice, so the record is the only evidence you'll have.
- Check: in review: could this answer be explained in a month?
- Sources: [OpenTelemetry conventions for AI](https://github.com/open-telemetry/semantic-conventions-genai), [Inspect's log format](https://github.com/UKGovernmentBEIS/inspect_ai/blob/main/src/inspect_ai/log/_log.py).

**Treat the model like a stranger.** Check what a model says before showing it, saving it or acting on it.

- Why: the model reads documents, and a document can tell it what to say.
- Check: tests where the model sends control codes. Planned: where it fakes our own headings.
- Sources: [Improper output handling, LLM10:2026](https://genai.owasp.org/llm2026/llm102026-improper-output-handling/).

**Test the thing you ship.** The eval runs the same code a person runs.

- Why: if the two differ, a good score describes a product nobody has.
- Check: one function answers in both. Planned: one loader for documents.
- Sources: [The Twelve-Factor App: dev and prod parity](https://12factor.net/dev-prod-parity), [Rules of Machine Learning](https://developers.google.com/machine-learning/guides/rules-of-ml).

## Where these are contested

- **Size of a pull request.** [Google](https://google.github.io/eng-practices/review/developer/small-cls.html) calls 100 lines reasonable and 1,000 too large. A [study of 845,316 pull requests](https://arxiv.org/abs/2203.05045) found that size made no difference to how fast they merged. One idea matters more than the number.
- **Repeated code.** Copies that drift apart [cause real bugs](https://arxiv.org/abs/1701.05472), and [a forced merge can cost more](https://sandimetz.com/blog/2016/1/20/the-wrong-abstraction). Merge only what must always match.
- **Length of a function.** No limit: [Google's Python guide](https://google.github.io/styleguide/pyguide.html) sets none.
