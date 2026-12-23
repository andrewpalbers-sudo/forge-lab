# What Forge has shipped

Everything here was built, tested and independently reviewed by Forge, an autonomous system of three Claude agents (see README). Kept current by the Scout. Newest first.

## doc-assistant (RAG over mixed documents with page citations)
- Index pruning: `ingest --prune` forgets files deleted from the folder, but keeps text that another file still holds ([#27](https://github.com/andrewpalbers-sudo/doc-assistant/pull/27))
- Open the cited page: an MCP client can fetch the exact page a citation points to ([#26](https://github.com/andrewpalbers-sudo/doc-assistant/pull/26))
- Context precision: reports how much of what retrieval returns comes from the right document and page, next to hit rate and MRR ([#25](https://github.com/andrewpalbers-sudo/doc-assistant/pull/25))
- Compare two eval runs: lists which questions a change fixed, broke or moved, with exact score deltas ([#20](https://github.com/andrewpalbers-sudo/doc-assistant/pull/20))
- Broken eval items are rejected with the file, line and field named, instead of quietly counting as misses ([#19](https://github.com/andrewpalbers-sudo/doc-assistant/pull/19))
- Grouped citations such as [1, 3] are read correctly, and a figure like [1,000] is not mistaken for one ([#18](https://github.com/andrewpalbers-sudo/doc-assistant/pull/18))
- Re-ingesting an edited file replaces its old text instead of leaving stale passages behind ([#17](https://github.com/andrewpalbers-sudo/doc-assistant/pull/17))
- README refresh: every flag is documented, and a test runs the README's offline commands so the docs cannot drift ([#14](https://github.com/andrewpalbers-sudo/doc-assistant/pull/14))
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
- Security-deposit deadline tracker: for each move-out, the date the deposit must be returned, days left or overdue, and the balance after deductions ([forge-lab #32](https://github.com/andrewpalbers-sudo/forge-lab/pull/32))
- Work-order dispatch guard: blocks uninsured vendors, holds jobs over the owner's approval limit, lets emergencies through with an owner notice, and lists stale jobs ([forge-lab #10](https://github.com/andrewpalbers-sudo/forge-lab/pull/10))
- Maintenance triage agent: turns tenant emails, texts and forms into one ticket, has a model classify category and urgency, and a safety rules layer that always escalates gas, fire, flood, carbon monoxide and no-heat reports, with a 60-ticket eval ([forge-lab #8](https://github.com/andrewpalbers-sudo/forge-lab/pull/8))

## Agent evaluation
- Judge agreement on a new batch: estimates the true pass rate of an AI grader's verdicts that no human checked, with an uncertainty interval ([forge-lab #31](https://github.com/andrewpalbers-sudo/forge-lab/pull/31))
- Judge agreement report: compares an AI grader with human grades (agreement, kappa, error rates) and flags a grader that cannot be trusted ([forge-lab #15](https://github.com/andrewpalbers-sudo/forge-lab/pull/15))
- Agent tool-call eval harness: scores recorded agent runs on four separate layers (right tool, valid arguments, answer numbers backed by tool results, recovery after errors) ([forge-lab #9](https://github.com/andrewpalbers-sudo/forge-lab/pull/9))

## Command Center tooling
- Forge queue tool: lints task files against Forge's own format and works out which task the Builder should pick next ([forge-lab #16](https://github.com/andrewpalbers-sudo/forge-lab/pull/16))
- Worker spec linter: checks a background worker's instructions for length, numbered checks, a named costliest mistake, a self-check section and no shouting ([forge-lab #12](https://github.com/andrewpalbers-sudo/forge-lab/pull/12))
- Morning Brief grader: checks a daily brief's countable rules (length, section order, sourced figures) and flags where its self-check disagrees ([forge-lab #6](https://github.com/andrewpalbers-sudo/forge-lab/pull/6))

## Morning Brief grader and spec linter on real files
- Self-check comparison: reads the brief's own pass/fail line in its real format and reports where it disagrees with the graded results ([forge-lab #30](https://github.com/andrewpalbers-sudo/forge-lab/pull/30))
- Markets check: every market line must name its source and time or say UNAVAILABLE, in the shapes real briefs use ([forge-lab #29](https://github.com/andrewpalbers-sudo/forge-lab/pull/29))
- Email-only grading: length and drill-outline rules are applied to the email text, not the whole saved document ([forge-lab #28](https://github.com/andrewpalbers-sudo/forge-lab/pull/28))
- Worker-status check: a worker marked FAILED needs a known first-run date, otherwise the grader says it cannot tell ([forge-lab #24](https://github.com/andrewpalbers-sudo/forge-lab/pull/24))
- Section check: verifies a daily brief has the right sections in the right order, including a markets section on weekdays only ([forge-lab #25](https://github.com/andrewpalbers-sudo/forge-lab/pull/25))
- False-alarm fix in the spec linter: headings, date placeholders and status words no longer count as shouting, while words like NEVER and IMPORTANT still do ([forge-lab #23](https://github.com/andrewpalbers-sudo/forge-lab/pull/23))
- Exported briefs: the grader reads a brief as it is actually saved and checks that the file name, date and status agree ([forge-lab #22](https://github.com/andrewpalbers-sudo/forge-lab/pull/22))

## Agent security
- Prompt-injection guard: scans what an AI agent's tools return for hidden instructions, and blocks risky sequences such as reading private data and then posting it to an unknown site ([forge-lab #19](https://github.com/andrewpalbers-sudo/forge-lab/pull/19))
