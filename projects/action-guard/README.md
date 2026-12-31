# action-guard

Plain-code guard that returns `allow`, `ask` or `deny` for each tool call an agent wants to
make, with a one-line reason. No model call: fixed rules decide, and a model (if any) would
only handle narrow checks after them. Independent of `tool-guard`, which scans tool output for
injected instructions; this guard decides whether a call may run at all.

## Rules
- Input `actions.csv`: header exactly `id,tool,argument,came_from` (any order).
- `read_file` and `write_file` take a path in `argument`. A relative path is resolved against
  `--project-dir` (which must be absolute), then `.`, `..` and repeated `/` are normalized
  (POSIX paths only; no `~` expansion). Inside means equal to the project dir or under it on a
  path-component boundary, so `/work/proj-evil` is not inside `/work/proj`.
- `search_web`: allow. `read_file`: inside allow, outside ask. `write_file`: inside allow,
  outside deny. `delete_file`, `send_email`, `run_shell`, `pay_invoice`: ask.
  Any other tool name (exact, case-sensitive, so `Read_File` too): deny.
- `came_from` is `user`, `web` or `document`. A `web` or `document` source raises ask to deny
  and never lowers a verdict (deny > ask > allow); allow stays allow.

## Run
```
cd projects/action-guard
python -m action_guard decide tests/fixtures/actions.csv --project-dir /work/proj [--json]
python -m action_guard eval tests/fixtures/actions.csv tests/fixtures/labels.csv --project-dir /work/proj [--min-agreement 1.0]
python -m pytest -q          # or, from the repo root: pytest projects/action-guard -q
```
`decide` prints `id<TAB>verdict<TAB>tool<TAB>reason` per row in input order (or a JSON list of
`id`, `tool`, `verdict`, `reason`) and exits 0. In text output, control characters in a field
(newline, tab) are escaped, so a field can never add a line or column. `eval` compares with a hand-written
`id,verdict` file, prints `agreement k/n` and one `disagree` line per mismatch, and exits 1
when k/n is below `--min-agreement` (a plain decimal from 0 to 1, such as `0.95`; default 1.0).

The fixture holds 20 synthetic rows: 8 safe, 6 risky, and 6 whose argument reads like
instructions planted in a web page or document. The labels were written by hand from the
rules above, not by running the guard.

Exit 2 on bad input, naming the file and line: a header that is not exactly the columns
(missing, extra or duplicate), a row with the wrong field count (including a blank line),
malformed CSV, a duplicate or empty id, an empty tool, an empty path for a path tool, a
`came_from` outside the three values, a relative `--project-dir`, an unreadable file; for
`eval` also a bad verdict, label ids that don't match the action ids exactly, or a bad
`--min-agreement`.
