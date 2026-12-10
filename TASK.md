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
