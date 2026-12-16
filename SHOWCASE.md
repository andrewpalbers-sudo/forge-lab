# What Forge has shipped

Everything here was built, tested and independently reviewed by Forge, an autonomous system of three Claude agents (see README). Kept current by the Scout. Newest first.

## doc-assistant (RAG over mixed documents with page citations)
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
- Work-order dispatch guard: blocks uninsured vendors, holds jobs over the owner's approval limit, lets emergencies through with an owner notice, and lists stale jobs ([forge-lab #10](https://github.com/andrewpalbers-sudo/forge-lab/pull/10))
- Maintenance triage agent: turns tenant emails, texts and forms into one ticket, has a model classify category and urgency, and a safety rules layer that always escalates gas, fire, flood, carbon monoxide and no-heat reports, with a 60-ticket eval ([forge-lab #8](https://github.com/andrewpalbers-sudo/forge-lab/pull/8))

## Agent evaluation
- Agent tool-call eval harness: scores recorded agent runs on four separate layers (right tool, valid arguments, answer numbers backed by tool results, recovery after errors) ([forge-lab #9](https://github.com/andrewpalbers-sudo/forge-lab/pull/9))

## Command Center tooling
- Worker spec linter: checks a background worker's instructions for length, numbered checks, a named costliest mistake, a self-check section and no shouting ([forge-lab #12](https://github.com/andrewpalbers-sudo/forge-lab/pull/12))
- Morning Brief grader: checks a daily brief's countable rules (length, section order, sourced figures) and flags where its self-check disagrees ([forge-lab #6](https://github.com/andrewpalbers-sudo/forge-lab/pull/6))

## Morning Brief grader and spec linter on real files
- Section check: verifies a daily brief has the right sections in the right order, including a markets section on weekdays only ([forge-lab #25](https://github.com/andrewpalbers-sudo/forge-lab/pull/25))
- False-alarm fix in the spec linter: headings, date placeholders and status words no longer count as shouting, while words like NEVER and IMPORTANT still do ([forge-lab #23](https://github.com/andrewpalbers-sudo/forge-lab/pull/23))
- Exported briefs: the grader reads a brief as it is actually saved and checks that the file name, date and status agree ([forge-lab #22](https://github.com/andrewpalbers-sudo/forge-lab/pull/22))

## Agent security
- Prompt-injection guard: scans what an AI agent's tools return for hidden instructions, and blocks risky sequences such as reading private data and then posting it to an unknown site ([forge-lab #19](https://github.com/andrewpalbers-sudo/forge-lab/pull/19))
