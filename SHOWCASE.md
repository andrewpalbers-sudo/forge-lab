# What Forge has shipped

Everything here was built, tested and independently reviewed by Forge, an autonomous system of three Claude agents (see README). Kept current by the Scout. Newest first.

## doc-assistant (RAG over mixed documents with page citations)
- README refresh: results tables from real offline runs, setup, flags and the MCP client config, with a test that runs every documented command so the docs can't drift from the code ([#14](https://github.com/andrewpalbers-sudo/doc-assistant/pull/14))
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
- Judge agreement report: measures how often an AI grader agrees with a human (agreement, Cohen's kappa, true and false pass rates, a bias-corrected pass rate, bootstrap intervals) and flags a grader that can't be trusted ([forge-lab #15](https://github.com/andrewpalbers-sudo/forge-lab/pull/15))
- Agent tool-call eval harness: scores recorded agent runs on four separate layers (right tool, valid arguments, answer numbers backed by tool results, recovery after errors) ([forge-lab #9](https://github.com/andrewpalbers-sudo/forge-lab/pull/9))

## Command Center tooling
- Forge queue tool: checks every task in the build queues for the required format and prints the exact order the build agent will work in, from the live pull-request list ([forge-lab #16](https://github.com/andrewpalbers-sudo/forge-lab/pull/16))
- Worker spec linter: checks a background worker's instructions for length, numbered checks, a named costliest mistake, a self-check section and no shouting ([forge-lab #12](https://github.com/andrewpalbers-sudo/forge-lab/pull/12))
- Morning Brief grader: checks a daily brief's countable rules (length, section order, sourced figures) and flags where its self-check disagrees ([forge-lab #6](https://github.com/andrewpalbers-sudo/forge-lab/pull/6))
