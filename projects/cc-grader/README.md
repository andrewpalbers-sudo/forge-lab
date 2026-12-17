# cc-grader

Grades the text of a Command Center Morning Brief against its mechanical checks, and reports where the brief's own `Self-check:` line disagrees. Self-checks miss countable things (a brief once claimed 9/9 at about 510 words); this counts them.

```
cd projects/cc-grader
pip install -r requirements.txt
python -m cc_grader tests/fixtures/over_length.txt --run-date 2026-12-09 --json
python -m cc_grader tests/fixtures/real_layout/mon_ok.txt --doc-name "2027-03-01 - Morning Brief - OK"
python -m cc_grader tests/fixtures/real_layout/failed_before_first_run.txt --run-date 2027-03-01 \
    --first-runs tests/fixtures/real_layout/first_runs.json
python -m pytest -q          # or, from the repo root: pytest projects/cc-grader -q
```

Exit code 0 when every graded check passes and the self-check agrees, 1 when not, 2 for bad input (missing file, unreadable `--first-runs`). `--run-date` defaults to the date in the title (`Morning Brief - Mon Mar 1, 2027 (America/Los_Angeles)`: a trailing note in parentheses is ignored). `--doc-name` is the Google Doc's name; without it B1 is SKIP. A UTF-8 byte-order mark and CRLF line ends, as Docs exports have them, are stripped before parsing. `--first-runs workers.json` (`{"Weekly Review": "2026-12-13"}`) supplies first-run dates, matched by worker name ignoring case, and wins over a date in the line.

## Checks

| ID | Check |
|---|---|
| B1 | `--doc-name` is exactly `YYYY-MM-DD - Morning Brief - OK` or `... - FAILED`, its date is the run date, and a `Status:` line, when present, starts with the same word. SKIP without `--doc-name` or without a run date |
| B2 | Sections VERDICT, WORKERS, TODAY, REPLIES NEEDED, DRILL, MARKETS, FLAGS appear once each in that order in the email part. A heading is `2. WORKERS (due since last brief)`, `WORKERS` or `## Workers`, in any case. MARKETS is optional when the run date is a Saturday or Sunday; SKIP when it is absent and there is no run date. Other headings are ignored |
| B3 | The email text (see below) is fewer than 450 words (a word is a token with a letter or digit; `-` and `##` markers don't count) |
| B5 | Every non-blank line in the MARKETS section, bulleted or not, names a source and a time: `source: NAME, 07:05 PT`, `(NAME, 7:51 AM PT)`, or a lead-in line `Source: NAME, updated Wed Mar 3 6:39 AM PST` above it. A line or paragraph with `UNAVAILABLE` and a reason passes, but not when it quotes another item's figure. SKIP when the section says `Markets closed` (unless it quotes an unsourced figure), is empty, or is absent |
| B6 | No worker line says `FAILED` before that worker's first run date. Lines look like `- Name: STATUS (first run DATE)` or `Name (first run DATE): STATUS`, with or without a bullet; DATE is `2027-03-06`, `Sat Mar 6, 2027`, `Sat Mar 6` (nearest year) or `today` (the run date). A `run day` is not a first run. SKIP, naming the worker, when a FAILED worker has no first-run date, and SKIP when there is no WORKERS section (`## Workers`, `2. WORKERS (...)` or `WORKERS`) |
| B7 | No drill outline (a `##` heading with "Drill" other than the DRILL section itself, or a line starting "Drill outline") in the email part |
| X1 | The last three non-blank lines of the whole file are `Self-check:`, `Read:`, `Friction:`, in that order (in a real Doc they follow the Doc-only text) |

B4, B8 ("email only the owner, no drafts") and B9 can't be graded from the text. X1 is this tool's own check, not one of the spec's. For the checks other than B3, B7 and X1, the email part is everything before a line `--- end of email ---` (the whole text if there is none).

## Which text is the email (B3, B7)

The Doc holds more than the email, so B3 and B7 grade only the email text. It is the first of these that applies:

1. the file given as `--email FILE` (the email as sent);
2. the lines above `--- end of email ---`;
3. unknown: both checks are SKIP, `email text not available`. With `--doc-proxy` they grade the Doc minus its Doc-only text instead, and the detail says PROXY.

Doc-only text starts at a line beginning `DRILL ANSWER OUTLINE`, `Model answer outline` or `RUN NOTES` and runs to the next numbered heading (a known section, or a name in capitals) or the end. The closing `Self-check:`, `Read:` and `Friction:` lines are never email text. B7 also fails when any of those labels is in the email text. A proxy B7 PASS is weak evidence, because the labelled blocks were removed before grading.

```
python -m cc_grader tests/fixtures/real_layout/doc_with_marker.txt --email tests/fixtures/real_layout/email_only.txt
python -m cc_grader tests/fixtures/real_layout/doc_no_marker.txt --doc-proxy
```

**Self-check comparison.** The brief's `Self-check: n/m ...` line agrees only when every graded FAIL is named there, nothing it names as failing is graded PASS, and the n/m count fits (all passed exactly when no failure is named). A bare `9/9` next to a graded FAIL is a disagreement. It reads `8/9 (B3 FAIL)` and `8/9 passed. Failed: B5 (reason). B8/B9: passed.`: the failing IDs run from `Failed:` to the first period after a closing parenthesis (or the end of the line), and IDs inside a reason or marked `passed` don't count. The last `Self-check:` line in the file is the one compared. X1 is never expected in it.

## Format assumption

The brief's text format here (headings, bullet shapes, end-of-email marker) is a documented synthetic stand-in, built without access to a real brief. If the real format differs, change the constants at the top of `cc_grader/grade.py` and `cc_grader/brief.py`; the fixtures in `tests/fixtures/` are synthetic.
