# spec-lint

Checks the plain text of a Command Center worker spec against RULES R14, so a spec that drifts (too long above its checks, a COSTLY MISTAKE line pointing at a check that was renumbered away, shouting) is caught before the worker is scheduled.

```
cd projects/spec-lint
pip install -r requirements.txt
python -m spec_lint tests/fixtures/broken.txt          # prints each rule, exits 1
python -m spec_lint tests/fixtures/clean.txt --json    # exits 0
python -m pytest -q          # or, from the repo root: pytest projects/spec-lint -q
```

Exit code 0 when every rule passes, 1 when any fails, 2 for bad input (missing or unreadable file). `--allow WORD` (repeatable) accepts an extra all-caps acronym.

## Rules

| ID | Rule |
|---|---|
| L1 | At most 450 words above the `CHECKS` heading (a word is a token with a letter or digit; `-`, `#`, `**` markers don't count) |
| L2 | 5 to 9 check lines under `CHECKS`, all with one letter prefix and numbered 1..n in order (`W1` ... `W6`) |
| L3 | A `COSTLY MISTAKE` line (or heading with text under it) names at least one check ID, and every ID it names is one of the checks. Rule references with the `R` prefix (`see R14`) are ignored, unless the checks themselves use `R` (`REFERENCE_PREFIXES` in `spec_lint/lint.py`) |
| L4 | A `SELF-CHECK` heading with at least one non-empty line under it, or an inline `SELF-CHECK: ...` line |
| L5 | No all-caps words (two or more capitals, like `NEVER`, `MUST`, `_NEVER_` or `'NEVER'`) except check IDs and other tokens with digits or underscores (`INB3`, `FOO_BAR`), the section names, file names (`TASK.md`), `code spans` and closed fenced code blocks (an unclosed fence hides nothing), and a short list of acronyms, time zones, status words and doc names (`API`, `PDF`, `PDT`, `PASS`, `FAIL`, `README`, `RULES`, ...; `SPEC`, `STATUS`, `CHANGELOG`, `YYYY-MM-DD`, `DRYRUN`, `NOT STARTED`, `ML`, `CS`; see `ACRONYMS` and `STATUS_PHRASES` in `spec_lint/lint.py`). A line made only of capitalised words is a heading and is exempt (`PERMISSION TIER`, `## EXPECTED RUNS`, `3. FAILURE BEHAVIOR (when a source is down):`), except for the `EMPHASIS` words (`NEVER`, `MUST`, `IMPORTANT`, `ALWAYS`, `CRITICAL`, `DO`, `NOT`, `DON'T`), which fail anywhere. `NOT` passes only inside `NOT STARTED` |

"One letter prefix" is read as one shared prefix of 1-3 capitals (`W1`, `INB1`), so a worker can use a short mnemonic.

## Format assumption

The spec layout here is a synthetic stand-in, built without access to a real spec.

- **Markers.** `CHECKS`, `SELF-CHECK` (or `SELF CHECK`) and `COSTLY MISTAKE(S)` are found in any case, with optional `#`s, `**bold**`, a `(note)` and a colon or dash: `## CHECKS (run each time)`, `**CHECKS**`, `## Self-check (before sending)`, `COSTLY MISTAKE — ...`. Text after a marker needs a colon or dash (`SELF-CHECK: end with ...`), so prose like "Checks are run daily" is not a marker; a bold or all-caps `COSTLY MISTAKE` may be followed by text directly. CHECKS itself takes no text after it. Any `Self-check: ...` line counts as the SELF-CHECK section. When the same marker appears twice, a `#` heading or an all-caps form wins over a plain one.
- **Check lines.** An ID (1-3 capitals and a number) at the start of a line, indented at most one space, optionally after `-`, `*` or `1.`, optionally in `**bold**`: `- W1: ...`, `- **W1:** ...`, `W1 ...`. More-indented lines are continuations.
- **Sections** end at the next marker, `#` heading or bold-only line (`**Output**`). Under CHECKS, a short label line ending in a colon (`Output:`) ends the list only when the next check-like line restarts the numbering (an example output); otherwise it is skipped. A bare word line like `Output` with no colon does not end a section, and tab-indented check lists are read as continuations.

If the real format differs, change the constants and patterns at the top of `spec_lint/lint.py`; the fixtures in `tests/fixtures/` are synthetic.
