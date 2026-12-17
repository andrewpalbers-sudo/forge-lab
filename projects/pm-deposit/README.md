# pm-deposit

When a tenant moves out, the manager has a fixed number of days to return the security deposit with an itemized list of deductions, and missing that date is expensive. Give this tool the move-outs and the return windows, and it lists each due date, the days left or overdue, and the balance owed to the tenant. It belongs to the property-management back office, next to pm-triage.

**Not legal advice.** The tool only adds days and subtracts amounts. It ships two invented jurisdictions (`MAPLE`, `RIVER`) and no real ones. Real return windows, what starts the clock and which deductions are allowed must come from your counsel.

```
cd projects/pm-deposit
pip install -r requirements.txt
python -m pm_deposit due tests/fixtures/moveouts.csv --rules tests/fixtures/rules.json --as-of 2026-12-15          # text
python -m pm_deposit due tests/fixtures/moveouts.csv --rules tests/fixtures/rules.json --as-of 2026-12-15 --json   # JSON
python -m pytest -q          # or, from the repo root: pytest projects/pm-deposit -q
```

Exit code 0 when nothing is overdue, 1 when at least one deposit is overdue (both commands above exit 1, because M02 is), 2 for bad input.

## Input

**Move-outs (CSV).** A header row naming `id`, `jurisdiction`, `move_out`, `deposit` and `deductions`, in any order; extra columns are ignored. Dates are `YYYY-MM-DD`. Amounts are plain numbers such as `1200` or `1200.00`. `deductions` is `label: amount` items separated by `;`, or blank for none.

```
id,jurisdiction,move_out,deposit,deductions
M02,MAPLE,2026-11-23,1200.00,carpet: 350.00; paint: 125.50
```

**Rules (JSON).** Each jurisdiction code and its window in calendar days, from 1 to 366: `{"MAPLE": 21, "RIVER": 30}`. Codes and ids are case-sensitive.

Input that would need a guess exits 2 and names the row: an unknown jurisdiction, a repeated id, a negative amount, a thousands comma, a date that doesn't exist, a deduction without its own label and amount.

## Output

| Field | Meaning |
|---|---|
| `due` | `move_out` plus `window_days` calendar days; weekends and holidays don't move it |
| `status` | `open`, `due_today` or `overdue` |
| `days_remaining`, `days_overdue` | whole days from `--as-of`; both are 0 on the due date, which is not overdue |
| `total_deductions` | exact sum of the items, in cents |
| `balance_due` | deposit minus deductions, never below 0.00 |
| `owed_by_tenant` | the part of the deductions above the deposit, else 0.00 |

JSON also repeats each move-out's inputs, with amounts as strings so no cents are lost. Rows are sorted by due date. The tool doesn't know which deposits have already been returned, so remove those rows from the file.

All fixtures are synthetic.
