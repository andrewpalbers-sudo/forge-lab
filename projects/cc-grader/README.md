# cc-grader

Grades the text of a Command Center Morning Brief against its mechanical checks, and reports where the brief's own `Self-check:` line disagrees. Self-checks miss countable things (a brief once claimed 9/9 at about 510 words); this counts them.

```
cd projects/cc-grader
pip install -r requirements.txt
python -m cc_grader tests/fixtures/over_length.txt --run-date 2026-12-09 --json
python -m pytest -q          # or, from the repo root: pytest projects/cc-grader -q
```

Exit code 0 when every graded check passes and the self-check agrees, 1 when not, 2 for bad input (missing file, unreadable `--first-runs`). `--run-date` defaults to the date in the title. `--first-runs workers.json` (`{"Weekly Review": "2026-12-13"}`) supplies first-run dates for workers whose line doesn't carry `(first run YYYY-MM-DD)`.

## Checks

| ID | Check |
|---|---|
| B1 | First line is `Morning Brief - <date>` and the date is the run date |
| B2 | Sections `## Today`, `## Calendar`, `## Markets`, `## Workers` appear in that order |
| B3 | Email-bound text is fewer than 450 words (a word is a token with a letter or digit; `-` and `##` markers don't count) |
| B5 | Every market bullet has `source: ...` and a time (`07:05`), or says `UNAVAILABLE` |
| B6 | No worker bullet `- Name: FAILED` before that worker's first run date |
| B7 | No drill outline (a heading with "Drill" or a line starting "Drill outline") in the email part |
| B8 | The email part ends with `Self-check:`, `Read:`, `Friction:` lines, in that order |

B4 and B9 need judgment and are not graded. The email part is everything before a line `--- end of email ---` (the whole text if there is none).

**Self-check comparison.** The brief's `Self-check: n/m ...` line agrees only when every graded FAIL is named there as `B<k> FAIL` nothing it names as failing is graded PASS, and the n/m count fits (all passed exactly when no failure is named). A bare `9/9` next to a graded FAIL is a disagreement.

## Format assumption

The brief's text format here (headings, bullet shapes, end-of-email marker) is a documented synthetic stand-in, built without access to a real brief. If the real format differs, change the constants at the top of `cc_grader/grade.py` and `cc_grader/brief.py`; the fixtures in `tests/fixtures/` are synthetic.
