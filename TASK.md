# Task queue (forge-lab)

Ordered by Score. Format and scoring rules: FORGE.md. One task per Builder run.

- [ ] **F1 Morning Brief grader.** Create `projects/cc-grader/`: a CLI that grades the text of a Morning Brief against its mechanical checks (B1 name, B2 section order, B3 email-bound text under 450 words, B5 every market line has a source and time or says UNAVAILABLE, B6 no worker marked FAILED before its first run date, B7 drill outline absent from the email part, plus the Self-check/Read/Friction closing lines) and reports where the brief's own self-check line disagrees. This is Layer 3 piece 2 of the Command Center: self-checks miss countable checks (a real brief claimed 9/9 at ~510 words).
  Done check: `pytest projects/cc-grader -q` passes, with synthetic fixtures (no real inbox data) proving: an over-length brief that self-claims 9/9 is reported B3 FAIL plus a self-check disagreement; a brief marking a not-yet-started worker FAILED is B6 FAIL; a clean brief passes every check. `python -m cc_grader <file> --run-date 2026-12-09 --json` prints per-check results.
  Score: 3+3+3+2 = 11
  Blocked by: none

- [ ] **F2 Property-manager triage agent (scaffold + eval).** Create `projects/pm-triage/`: maintenance requests (email/SMS/form text) are normalized into one ticket schema, classified for category and urgency by an LLM behind an interface (fake client in tests), with a rules layer that escalates safety keywords (gas, fire, flood, no heat, CO) no matter what the model says. Include 60 synthetic tickets with labels and an eval command. First prototype of the side-income offer and a forward-deployed portfolio piece.
  Done check: `pytest projects/pm-triage -q` passes; `python -m pm_triage eval --fake` prints category accuracy, urgency accuracy and emergency recall, and emergency recall is 1.0 on the fixture because the rules layer overrides a fake model that misses emergencies.
  Score: 3+3+2+3 = 11
  Blocked by: none

- [ ] **F3 Worker spec linter.** Create `projects/spec-lint/`: checks the plain text of a Command Center worker spec: words above CHECKS at most 450, 5 to 9 numbered checks sharing one letter prefix, a COSTLY MISTAKE line naming existing check IDs, a SELF-CHECK section, and no all-caps shouting words outside IDs. Turns RULES R14 into a check.
  Done check: `pytest projects/spec-lint -q` passes with synthetic specs covering each rule passing and failing; `python -m spec_lint <file>` exits 1 on any failure and prints the rule.
  Score: 3+3+3+1 = 10
  Blocked by: none

- [ ] **F4 Agent tool-call eval harness.** Create `projects/agent-evals/`: scores recorded agent runs (JSON lines of messages, tool calls, tool results and a final answer) against expected behavior on four separate layers: tool selection (F1 on tool names, including cases where no tool should be called), argument validity (JSON-schema check per tool), result use (every number in the final answer appears in some tool result), and error recovery (after a tool error the agent retries with changed arguments, falls back, or stops within a retry limit). Ships with synthetic runs and a CLI report. Shows agent evaluation beyond "did it call the right tool".
  Done check: `pytest projects/agent-evals -q` passes with synthetic fixtures proving: a run that picks the right tool but quotes a number no tool returned fails result use only; an over-eager run that calls a tool on a no-tool case lowers selection F1; a run that repeats the same failing call past the limit fails recovery; a clean run passes all four. `python -m agent_evals report <fixtures.jsonl> --json` prints per-layer scores. No network or API key.
  Score: 3+3+2+3 = 11
  Blocked by: none

- [ ] **F5 Work-order dispatch guard (pm-triage).** Add a rules module to `projects/pm-triage/` that checks synthetic work orders against vendor and owner records before dispatch: block a vendor whose insurance certificate is expired or missing, hold a job whose estimate exceeds that owner's approval limit until approved (emergencies from F2's safety rules go through and are flagged for notice), and list jobs open longer than a configurable number of days. These are the maintenance pain points small property managers report most, and the check is pure code, so it is exact.
  Done check: `pytest projects/pm-triage -q` passes with synthetic CSV fixtures covering each rule passing and failing (expired certificate, missing certificate, over-limit estimate, over-limit emergency, stale job, clean job); `python -m pm_triage guard <orders.csv> --vendors <v.csv> --owners <o.csv> --as-of 2026-12-10 --json` prints one decision and reason per work order.
  Score: 3+3+3+2 = 11
  Blocked by: F2
