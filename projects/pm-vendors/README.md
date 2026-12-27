# pm-vendors

A property manager hands out repair jobs to plumbers, HVAC techs and painters, and the bad ones show up as callbacks (coming back for the same problem) and invoices well above the estimate. Give this tool a month or a year of work orders and it scores each vendor and flags the ones worth a conversation. It belongs to the property-management back office, next to pm-triage and pm-deposit.

```
cd projects/pm-vendors
pip install -r requirements.txt
python -m pm_vendors scorecard tests/fixtures/orders.csv                 # text
python -m pm_vendors scorecard tests/fixtures/orders.csv --json          # JSON
python -m pm_vendors scorecard tests/fixtures/orders.csv --min-jobs 3
python -m pytest -q          # or, from the repo root: pytest projects/pm-vendors -q
```

Exit code 0 when no vendor is REVIEW, 1 when at least one is (the fixture exits 1: PLUMB1 has 2 callbacks in 5 jobs), 2 for bad input.

## Input

A CSV with a header naming `order_id,vendor_id,opened,completed,estimate,invoice,callback`, in any order; extra columns are ignored. Dates are `YYYY-MM-DD`. Amounts are plain numbers with at most two decimals (`1250` or `1250.00`). `completed` and `invoice` may be blank. `callback` is `yes` or `no` (lowercase): the vendor had to come back for the same problem.

Input that would need a guess exits 2 and names the line: a bad date, `completed` before `opened`, an estimate of 0 or less, a negative invoice, a `callback` other than `yes`/`no`, a repeated `order_id`, a missing column, an unreadable file.

## Output, per vendor

| Field | Meaning |
|---|---|
| `completed`, `open` | orders with and without a completed date; an open order counts nowhere else |
| `median_days` | median days from opened to completed, one decimal (mean of the two middle values for an even count) |
| `over_estimate_rate` | invoiced completed orders whose invoice is strictly above 1.10 x the estimate, over invoiced completed orders; null if none |
| `callback_rate` | callbacks among completed orders; null if none completed |
| `status` | `REVIEW` if completed >= `--min-jobs` (default 5) and callback_rate > 0.20 or over_estimate_rate > 0.30; `OK` if enough jobs and neither; `TOO_FEW` otherwise, never REVIEW |
| `reasons` | `callback` and/or `over_estimate` for a REVIEW vendor |

Thresholds are compared exactly (1 of 5 callbacks is 0.20, not over; an invoice of exactly 110.00 on a 100.00 estimate is not over). Rows sort REVIEW first, then callback_rate high to low with null last, then vendor_id. All fixtures are invented.
