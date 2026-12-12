# Backlog (ideas not yet promoted)

The Scout adds ideas here with scores; ideas reaching 8 move to a TASK.md. Ideas older than 30 days that never reached 8 are dropped.

| Added | Idea | Repo | Score | Note |
|---|---|---|---|---|
| 2026-12-10 | Drive ID checker: validate every Drive/task ID listed in a pasted CONTEXT doc for format and duplicates (RULES R11) | forge-lab | 2+2+3+1 = 8 | Offline it can only check format and duplicates, not existence |
| 2026-12-10 | doc-assistant hosted demo (Streamlit share) | doc-assistant | 3+1+2+3 = 9 | Needs an API key and deployment; blocked until Andrew provides one, so not promotable |
| 2026-12-10 | Small-model fine-tune versus prompting versus RAG comparison on one narrow task | doc-assistant | 2+1+1+3 = 7 | Needs a model download and GPU; out of scope for cloud checks unless Andrew runs it on his PC |
| 2026-12-10 | Owner-approval request drafter for property managers: the LLM drafts the request with job, estimate and photos list; nothing is sent | forge-lab | 3+2+2+2 = 9 | F5 has landed; still waiting behind higher-scoring tasks (2026-12-11) |
| 2026-12-10 | Faithfulness-judge calibration set for doc-assistant: 40 hand-labeled synthetic answers over the fixture corpus (SUPPORTED / PARTIAL / UNSUPPORTED) plus `python -m docqa eval --judge-calibrate` reporting kappa against those labels | doc-assistant | 3+2+2+3 = 10 | Offline it can only run with the fake judge, so the real agreement number is a PC run with an API key; verifiable drops to 2. Do after the judge-agree idea so the metric code exists |
| 2026-12-11 | Owner monthly packet (pm-ledger follow-on): from F9's reconciled month, write one Markdown or HTML statement per owner with income, fees, maintenance from pm-triage work orders and net, with totals checked against the ledger | forge-lab | 3+3+2+2 = 10 | Blocked by F9; owner packets are the other top accounting time sink |
| 2026-12-11 | Year-end vendor 1099 summary: total synthetic vendor payments per tax year, flag vendors over the reporting threshold with no tax-ID-on-file flag | forge-lab | 2+3+3+1 = 9 | Pure code; low portfolio signal; after F9 |
| 2026-12-12 | Lease term extractor and lease audit (split from the 2026-12-10 lease-file audit idea) | forge-lab | 3+3+2+3 = 11 | Promoted 2026-12-12 as F10 and F11 |
| 2026-12-12 | Failure-step localizer for recorded agent runs (rules mark steps, budgeted trace compaction, detection rate and alignment within k) | forge-lab | 3+3+2+3 = 11 | Promoted 2026-12-12 as F12 |
| 2026-12-12 | Context precision for doc-assistant evals | doc-assistant | 3+3+3+2 = 11 | Promoted 2026-12-12 as T13 |
| 2026-12-12 | Version-aware retrieval for doc-assistant | doc-assistant | 3+3+2+3 = 11 | Promoted 2026-12-12 as T14 |
| 2026-12-12 | Cross-system record diff for property managers: compare a synthetic rent-roll export with a tenant-portal export (names, units, rent, lease end) and list every mismatch, so the same data typed into two systems stops drifting | forge-lab | 2+3+3+1 = 9 | Double data entry is the top hidden cost in a vendor survey; low portfolio signal |
| 2026-12-12 | judge-agree `--apply-to`: corrected pass rate for a new unlabeled batch of judge grades, with an interval that carries the TPR/TNR uncertainty from the labeled set | forge-lab | 3+3+3+2 = 11 | From F6's progress entry. Not promoted: 6-task cap this run |
| 2026-12-12 | Forge queue in the reports: the Gatekeeper and Scout run `forge_queue ready` on saved PR lists instead of stating queue facts by hand | forge-lab | 3+2+3+1 = 9 | Changes agent prompts, not code; a proposal for Andrew rather than a task |
