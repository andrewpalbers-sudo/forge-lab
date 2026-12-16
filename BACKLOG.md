# Backlog (ideas not yet promoted)

The Scout adds ideas here with scores; ideas reaching 8 move to a TASK.md. Ideas older than 30 days that never reached 8 are dropped.

| Added | Idea | Repo | Score | Note |
|---|---|---|---|---|
| 2026-12-15 | judge-agree `--apply-to` (first logged 2026-12-12 in scout PR #17) | forge-lab | 3+3+3+2 = 11 | Promoted 2026-12-15 as F23 |
| 2026-12-15 | Security-deposit deadline tracker for property managers | forge-lab | 3+3+3+2 = 11 | Promoted 2026-12-15 as F24 |
| 2026-12-15 | MCP `get_page(file, page)` tool so a client can open the page an answer cites | doc-assistant | 3+3+3+2 = 11 | Wait for T11: a new tool added first would bypass the `--allow` scope |
| 2026-12-15 | Delinquency aging report for property managers: apply synthetic payments oldest-charge-first and bucket what is owed into 0-30, 31-60, 61-90 and 90+ days | forge-lab | 3+3+3+1 = 10 | Overlaps F9's matching; after F9 (#20) merges |
| 2026-12-15 | Prune deleted files from the doc-assistant index (`ingest --prune`) | doc-assistant | 3+3+3+1 = 10 | Follow-on to T15, which leaves deletions out of scope |
| 2026-12-15 | Harness audit linter: report boosters, duplicated rules and word counts in a prompt or skill file, before and after an edit | forge-lab | 2+2+3+2 = 9 | From the week's AI news on lean agent harnesses; overlaps spec-lint |
| 2026-12-10 | Drive ID checker: validate every Drive/task ID listed in a pasted CONTEXT doc for format and duplicates (RULES R11) | forge-lab | 2+2+3+1 = 8 | Offline it can only check format and duplicates, not existence |
| 2026-12-10 | doc-assistant hosted demo (Streamlit share) | doc-assistant | 3+1+2+3 = 9 | Needs an API key and deployment; blocked until Andrew provides one, so not promotable |
| 2026-12-10 | Lease-file audit agent with synthetic leases (checklist extraction + citations) | forge-lab | 3+3+1+3 = 10 | F2 has landed. Not promoted on 2026-12-11 only because of the 6-task cap; split into extraction then audit so each half is one night |
| 2026-12-10 | Small-model fine-tune versus prompting versus RAG comparison on one narrow task | doc-assistant | 2+1+1+3 = 7 | Needs a model download and GPU; out of scope for cloud checks unless Andrew runs it on his PC |
| 2026-12-10 | Owner-approval request drafter for property managers: the LLM drafts the request with job, estimate and photos list; nothing is sent | forge-lab | 3+2+2+2 = 9 | F5 has landed; still waiting behind higher-scoring tasks (2026-12-11) |
| 2026-12-10 | Faithfulness-judge calibration set for doc-assistant: 40 hand-labeled synthetic answers over the fixture corpus (SUPPORTED / PARTIAL / UNSUPPORTED) plus `python -m docqa eval --judge-calibrate` reporting kappa against those labels | doc-assistant | 3+2+2+3 = 10 | Offline it can only run with the fake judge, so the real agreement number is a PC run with an API key; verifiable drops to 2. Do after the judge-agree idea so the metric code exists |
| 2026-12-11 | Context precision for doc-assistant evals: per question, the share of the top-k passages that come from the expected document and page or contain an expected keyword, reported next to hit@k and MRR (a RAGAS-style retrieval metric that needs no LLM) | doc-assistant | 3+3+3+2 = 11 | Not promoted: 6-task cap this run. Strong next pick for doc-assistant |
| 2026-12-11 | Version-aware retrieval: tag each document with an effective date (from its name or first page) and, when two documents answer the same question, prefer the current one and say the older one is superseded; the hard eval set already has the old-vs-current return policy questions to measure it | doc-assistant | 3+3+2+3 = 11 | Not promoted: 6-task cap this run |
| 2026-12-11 | Owner monthly packet (pm-ledger follow-on): from F9's reconciled month, write one Markdown or HTML statement per owner with income, fees, maintenance from pm-triage work orders and net, with totals checked against the ledger | forge-lab | 3+3+2+2 = 10 | Blocked by F9; owner packets are the other top accounting time sink |
| 2026-12-11 | Year-end vendor 1099 summary: total synthetic vendor payments per tax year, flag vendors over the reporting threshold with no tax-ID-on-file flag | forge-lab | 2+3+3+1 = 9 | Pure code; low portfolio signal; after F9 |
