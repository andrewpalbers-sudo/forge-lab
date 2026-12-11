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
| L3 | A `COSTLY MISTAKE` line names at least one check ID, and every ID it names is one of the checks |
| L4 | A `SELF-CHECK` heading with at least one non-empty line under it |
| L5 | No all-caps words (two or more capitals, like `NEVER` or `MUST`) except check IDs, the section names, text in `code spans`, and a short list of acronyms and status words (`API`, `PDF`, `UTC`, `PASS`, `FAIL`, ...; see `ACRONYMS` in `spec_lint/lint.py`) |

## Format assumption

The spec layout here is a synthetic stand-in, built without access to a real spec. Headings may be `CHECKS`, `CHECKS:` or `## CHECKS` (any case, same for `SELF-CHECK`). A check line is an ID of 1-3 capitals and a number at the start of the line, optionally after `-`, `*` or `1.`, optionally in `**bold**`, then `:`, `.`, `-` or a space. The checks section ends at the next `#` heading, the `SELF-CHECK` heading or a `COSTLY MISTAKE` line. If the real format differs, change the constants and patterns at the top of `spec_lint/lint.py`; the fixtures in `tests/fixtures/` are synthetic.
