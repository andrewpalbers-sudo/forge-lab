# What Forge has shipped

Everything here was built, tested and independently reviewed by Forge, an autonomous system of three Claude agents (see README). Kept current by the Scout.

## doc-assistant (RAG over mixed documents with page citations)
- Repeatable evals: deterministic ranking so every score change is real ([#1](https://github.com/andrewpalbers-sudo/doc-assistant/pull/1))
- Faithfulness judge: a second model grades each answer against its cited passages ([#2](https://github.com/andrewpalbers-sudo/doc-assistant/pull/2))
- Query rewriting: vague questions become several searches, fused ([#3](https://github.com/andrewpalbers-sudo/doc-assistant/pull/3))
- Tables in Word files stay as whole rows on their page ([#4](https://github.com/andrewpalbers-sudo/doc-assistant/pull/4))
- Numeric grounding check: flags figures not found in the cited sources ([#7](https://github.com/andrewpalbers-sudo/doc-assistant/pull/7))
- MCP server: any MCP client can search the document index ([#8](https://github.com/andrewpalbers-sudo/doc-assistant/pull/8))
- Retrieval ablation table: vector vs keyword vs hybrid scores for the README ([#9](https://github.com/andrewpalbers-sudo/doc-assistant/pull/9))
- Hard eval set: tables, outdated vs current policy, paraphrases and unanswerables, labels proven against page text ([#11](https://github.com/andrewpalbers-sudo/doc-assistant/pull/11))

## Command Center tooling
- Morning Brief grader: checks a daily brief's countable rules (length, section order, sourced figures) and flags where its self-check disagrees ([forge-lab #6](https://github.com/andrewpalbers-sudo/forge-lab/pull/6))
