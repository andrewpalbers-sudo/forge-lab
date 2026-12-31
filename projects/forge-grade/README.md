# forge-grade

Grades the text of a daily Forge report with three countable checks, so a script and not the report's own self-check decides them (RULES R20). The Weekly Review found these checks failing in 4 of 6 reports.

```
cd projects/forge-grade
pip install -r requirements.txt
python -m forge_grade tests/fixtures/clean.txt          # FG1-FG3 PASS, exits 0
python -m forge_grade tests/fixtures/escaped.txt --json # a Google Doc export with \- \# escapes
python -m pytest -q          # or, from the repo root: pytest projects/forge-grade -q
```

The tool reads sections from lines that equal `Verdict`, `Merged`, `Sent back`, `Needs Andrew`, `Queue` or `Health`. Before it parses anything, it removes the backslash in front of `#`, `-`, `[`, `]` and `_`.

| ID | Check | SKIP when |
|---|---|---|
| FG1 | In Health, `<m> merged (<b> build, <s> scout) of <o> opened` must have b + s = m and m <= o | no Health section, or no line in that shape |
| FG2 | Every `- ` line in Needs Andrew other than `- none` must have an `https://` URL and end with ` : <reason>`. The reason is the text after the last ` : `, must be at least 4 words, and must not start with the whole word `same`, `no change` or `round` (any case). A FAIL lists the failing line numbers, counted from the first line after the heading. | no Needs Andrew section (a section with no items PASSes) |
| FG3 | Lines starting `Self-check: n/m` (integers) give exactly one value, with m > 0 and n <= m. It also FAILs, with `self_check_disagrees: true`, when it claims n = m while FG1 or FG2 FAILed. | never: a missing line FAILs |

A heading that appears twice makes its check FAIL, because the tool can't tell which copy is the real one. `--json` lists SKIPped checks under `skipped`.

The tool exits 0 when no check FAILs, 1 when any check FAILs, and 2 for an empty, whitespace-only or unreadable file. A SKIP never counts as a pass: it means the check could not run, so read the report by hand.

The section names and line shapes are a synthetic stand-in for the real report, which lives in Drive. They are named constants at the top of `forge_grade/grade.py`. Run the tool once on a real report and adjust them if they differ.
