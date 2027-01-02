# What Forge has shipped

Everything here was built, tested and independently reviewed by Forge, an autonomous system of three Claude agents (see README). Kept current by the Scout. Newest first.

## doc-assistant (RAG over mixed documents with page citations)
- Token usage line: an eval run can report how many tokens it used, so a model swap shows its cost ([#35](https://github.com/andrewpalbers-sudo/doc-assistant/pull/35))
- Cut-off answers flagged: an answer that hit the model's length limit is marked as possibly incomplete instead of looking finished ([#34](https://github.com/andrewpalbers-sudo/doc-assistant/pull/34))
- Superseded documents: answers mark an older file as superseded by a newer one and the model is told to prefer the new one ([#32](https://github.com/andrewpalbers-sudo/doc-assistant/pull/32))
- Chunk-size sweep: a script that measures how chunk size changes retrieval quality, for the README results table ([#31](https://github.com/andrewpalbers-sudo/doc-assistant/pull/31))
- Eval triage: explains each missed eval question as found at the top, ranked low, wrong page or wrong document ([#30](https://github.com/andrewpalbers-sudo/doc-assistant/pull/30))
- Prune deleted files: one command removes files you deleted from the folder out of the search index ([#27](https://github.com/andrewpalbers-sudo/doc-assistant/pull/27))
- Open the cited page: an MCP client can fetch the exact page an answer cites ([#26](https://github.com/andrewpalbers-sudo/doc-assistant/pull/26))
- Context precision: evals now also report how much of what the model reads is relevant, not only whether the right page was found ([#25](https://github.com/andrewpalbers-sudo/doc-assistant/pull/25))
- Compare two eval runs: lists which questions a change fixed, broke or moved ([#20](https://github.com/andrewpalbers-sudo/doc-assistant/pull/20))
- Broken eval items rejected: a malformed eval question can no longer silently count as a miss ([#19](https://github.com/andrewpalbers-sudo/doc-assistant/pull/19))
- Grouped citations like [1, 2] are read correctly ([#18](https://github.com/andrewpalbers-sudo/doc-assistant/pull/18))
- Edited files replace their old version in the index instead of leaving stale text citable ([#17](https://github.com/andrewpalbers-sudo/doc-assistant/pull/17))
- README refresh: documents every command, the eval gate and the real-embedding results ([#14](https://github.com/andrewpalbers-sudo/doc-assistant/pull/14))
- Per-document access control: a search or answer can be limited to named documents, and nothing outside them reaches the model or a citation ([#12](https://github.com/andrewpalbers-sudo/doc-assistant/pull/12))
- Hard eval set: tables, outdated vs current policy, paraphrases and unanswerables, labels proven against page text ([#11](https://github.com/andrewpalbers-sudo/doc-assistant/pull/11))
- Retrieval ablation table: vector vs keyword vs hybrid scores for the README ([#9](https://github.com/andrewpalbers-sudo/doc-assistant/pull/9))
- MCP server: any MCP client can search the document index ([#8](https://github.com/andrewpalbers-sudo/doc-assistant/pull/8))
- Numeric grounding check: flags figures not found in the cited sources ([#7](https://github.com/andrewpalbers-sudo/doc-assistant/pull/7))
- Tables in Word files stay as whole rows on their page ([#4](https://github.com/andrewpalbers-sudo/doc-assistant/pull/4))
- Query rewriting: vague questions become several searches, fused ([#3](https://github.com/andrewpalbers-sudo/doc-assistant/pull/3))
- Faithfulness judge: a second model grades each answer against its cited passages ([#2](https://github.com/andrewpalbers-sudo/doc-assistant/pull/2))
- Repeatable evals: deterministic ranking so every score change is real ([#1](https://github.com/andrewpalbers-sudo/doc-assistant/pull/1))

## Property-management back office (side-income prototype)
- Rental application check: flags missing fields, a low income-to-rent ratio and inconsistent dates, so staff stop chasing applicants by hand ([forge-lab #45](https://github.com/andrewpalbers-sudo/forge-lab/pull/45))
- Owner approval drafter: a model drafts the repair-approval request and code checks the job, vendor and dollar amounts before anything is used, falling back to a fixed template ([forge-lab #40](https://github.com/andrewpalbers-sudo/forge-lab/pull/40))
- Delinquency aging: what each unit owes, bucketed by how late (0-30, 31-60, 61-90, 90+ days), with payments applied oldest charge first ([forge-lab #39](https://github.com/andrewpalbers-sudo/forge-lab/pull/39))
- Vendor scorecard: per vendor, how fast jobs finish, how often they come back and how often invoices run over the estimate, with a flag for vendors to review ([forge-lab #37](https://github.com/andrewpalbers-sudo/forge-lab/pull/37))
- Security-deposit deadline tracker: for each move-out, the legal return date, days left or overdue, and itemized deductions ([forge-lab #32](https://github.com/andrewpalbers-sudo/forge-lab/pull/32))
- Work-order dispatch guard: blocks uninsured vendors, holds jobs over the owner's approval limit, lets emergencies through with an owner notice, and lists stale jobs ([forge-lab #10](https://github.com/andrewpalbers-sudo/forge-lab/pull/10))
- Maintenance triage agent: turns tenant emails, texts and forms into one ticket, has a model classify category and urgency, and a safety rules layer that always escalates gas, fire, flood, carbon monoxide and no-heat reports, with a 60-ticket eval ([forge-lab #8](https://github.com/andrewpalbers-sudo/forge-lab/pull/8))

## Agent evaluation
- Forge report grader: checks the nightly build report's own rules and where its self-check disagrees ([forge-lab #43](https://github.com/andrewpalbers-sudo/forge-lab/pull/43))
- Agent trace summarizer: per tool, how often it ran, failed and how slow it was, with an error-rate gate for CI ([forge-lab #44](https://github.com/andrewpalbers-sudo/forge-lab/pull/44))
- Rubric scorer with calibration: a model answers yes/no questions about documents with a probability and a verified quote, and the report shows whether its confidence matches how often it is right ([forge-lab #38](https://github.com/andrewpalbers-sudo/forge-lab/pull/38))
- Judge agreement, corrected: estimates a true pass rate for a new batch by correcting an AI judge's score with its measured error rates ([forge-lab #31](https://github.com/andrewpalbers-sudo/forge-lab/pull/31))
- Judge agreement report: measures how often an AI judge agrees with human grades beyond chance ([forge-lab #15](https://github.com/andrewpalbers-sudo/forge-lab/pull/15))
- Agent tool-call eval harness: scores recorded agent runs on four separate layers (right tool, valid arguments, answer numbers backed by tool results, recovery after errors) ([forge-lab #9](https://github.com/andrewpalbers-sudo/forge-lab/pull/9))

## Command Center tooling
- Queue linter: reads a task list, checks every task's format and score, and reports what is ready to build ([forge-lab #16](https://github.com/andrewpalbers-sudo/forge-lab/pull/16))
- Worker spec linter: checks a background worker's instructions for length, numbered checks, a named costliest mistake, a self-check section and no shouting ([forge-lab #12](https://github.com/andrewpalbers-sudo/forge-lab/pull/12))
- Morning Brief grader: checks a daily brief's countable rules (length, section order, sourced figures) and flags where its self-check disagrees ([forge-lab #6](https://github.com/andrewpalbers-sudo/forge-lab/pull/6))

## Morning Brief grader and spec linter on real files
- Self-check line: the grader reads the brief's own pass count and flags where it disagrees with the graded result ([forge-lab #30](https://github.com/andrewpalbers-sudo/forge-lab/pull/30))
- Market lines: every figure must carry a source and time, in the shapes real briefs use ([forge-lab #29](https://github.com/andrewpalbers-sudo/forge-lab/pull/29))
- Email-only grading: length and outline rules apply to the email text, not the whole Doc ([forge-lab #28](https://github.com/andrewpalbers-sudo/forge-lab/pull/28))
- First-run dates: a worker marked failed before its first run date is caught, and a missing date cannot pass ([forge-lab #24](https://github.com/andrewpalbers-sudo/forge-lab/pull/24))
- Section check: verifies a daily brief has the right sections in the right order, including a markets section on weekdays only ([forge-lab #25](https://github.com/andrewpalbers-sudo/forge-lab/pull/25))
- False-alarm fix in the spec linter: headings, date placeholders and status words no longer count as shouting, while words like NEVER and IMPORTANT still do ([forge-lab #23](https://github.com/andrewpalbers-sudo/forge-lab/pull/23))
- Exported briefs: the grader reads a brief as it is actually saved and checks that the file name, date and status agree ([forge-lab #22](https://github.com/andrewpalbers-sudo/forge-lab/pull/22))

## Agent security
- Action guard: decides allow, ask or deny for each action an agent wants to take, in plain code, and is scored against hand-labeled cases ([forge-lab #42](https://github.com/andrewpalbers-sudo/forge-lab/pull/42))
- Prompt-injection guard: scans what an AI agent's tools return for hidden instructions, and blocks risky sequences such as reading private data and then posting it to an unknown site ([forge-lab #19](https://github.com/andrewpalbers-sudo/forge-lab/pull/19))
