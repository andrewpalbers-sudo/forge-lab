# pm-apply

Rental application completeness check for a small property manager: which applications are
ready, which are missing something, and which need a person to look at the income. Part of
the property-management back office prototypes (alongside pm-triage, pm-aging, pm-deposit,
pm-vendors and pm-approvals); independent of all of them.

## Rules
- `applications.csv` has exactly the columns `app_id,monthly_income,rent,id_provided,signed`
  (any order). Money is dollars with at most two decimals (`1000`, `1000.5`, `1000.50`; ASCII digits,
  at most 12 before the point; no `$`, commas or signs), read as integer cents. `id_provided` and `signed` are `yes` or `no`
  (lowercase). Surrounding spaces are trimmed; blank lines are skipped.
- **INCOMPLETE** when any field is blank (`missing_field:<name>`, in column order),
  `id_provided` is `no` (`no_id`) or `signed` is `no` (`unsigned`).
- **REVIEW** when the application is otherwise complete but `monthly_income / rent` is below
  `--min-ratio` (default 3.0), reason `income_ratio`. The comparison is exact, in integer cents
  and a fraction, never floats: 3000.00 on 1000.00 is OK, 2999.99 is REVIEW.
- **OK** otherwise.
- INCOMPLETE wins over REVIEW. An INCOMPLETE application still lists `income_ratio` when income
  and rent are both present and below the ratio, so the person fixing it sees both problems.

**REVIEW is a prompt for a human decision, never a denial.** The tool reads no personal
attribute beyond these five columns, and it makes no decision about any applicant: it only
sorts the paperwork. Income-ratio rules can interact with fair-housing and source-of-income
laws; whoever uses this decides how REVIEW is handled.

## Run
```
cd projects/pm-apply
python -m pm_apply check tests/fixtures/applications.csv                    # text
python -m pm_apply check tests/fixtures/applications.csv --min-ratio 2.5 --json
python -m pytest -q          # or, from the repo root: pytest projects/pm-apply -q
```
Text prints one tab-separated line per application (`app_id`, status, reasons), then
`ok=<n> review=<n> incomplete=<n>`. Control characters in an `app_id` are escaped so a field
cannot forge an extra line. JSON has `min_ratio`, `applications` (each with `app_id`, `status`,
`reasons`) and `counts`.

Exit codes: 0 every application OK (including a file with no applications); 1 any INCOMPLETE
or REVIEW; 2 bad input, reported with its line number: a missing, extra or duplicate header
column; a row with the wrong field count (an unquoted `3,000.00` is one); a malformed CSV
(`csv.Error`, read in strict mode); a blank or duplicate `app_id`; an amount that is not dollars
with at most two decimals; a `rent` of zero; a `yes`/`no` field with any other value; a
`--min-ratio` that is not a plain number above zero (`3`, `2.5`; up to six digits each side);
an empty or unreadable file.

The fixture data is synthetic.
