# pm-aging

Delinquency aging report for a small property manager: which units owe rent, how much, and
how long it has been owed. Part of the property-management back office prototypes
(alongside pm-triage, pm-ledger and pm-deposit); independent of all of them.

## Rules
- `charges.csv`: `charge_id,unit,due_date,amount`. `payments.csv`: `payment_id,unit,date,amount`.
- Amounts are dollars with at most two decimals (`1000`, `1000.5`, `1000.50`; no `$`, commas or
  signs), read as integer cents and above zero. Dates are `YYYY-MM-DD`.
- Only charges due on or before `--as-of` count; payments dated after `--as-of` are ignored.
- Within one unit (exact string match, so `5` and `15` are separate), payments in date then
  payment_id order pay that unit's counted charges oldest due_date first, ties by charge_id.
  Money left over is the unit's `credit`; it is never applied to a charge.
- Age = as-of minus due_date in days. Buckets: `0-30` (0 to 30), `31-60`, `61-90`, `90+` (91 or more).

## Run
```
cd projects/pm-aging
python -m pm_aging report tests/fixtures/charges.csv tests/fixtures/payments.csv --as-of 2026-12-31          # text
python -m pm_aging report tests/fixtures/charges.csv tests/fixtures/payments.csv --as-of 2026-12-31 --json   # JSON
python -m pytest -q          # or, from the repo root: pytest projects/pm-aging -q
```
Text prints one row per unit (buckets, balance, credit) and a `TOTAL` row. JSON has `as_of`,
`units` (each with the bucket amounts, `balance`, `credit` and the `open` charges with their
age) and `total`; every money value is a string with two decimals.

Exit codes: 0 nothing owed; 1 some balance owed; 2 bad input (a bad date, a zero or negative
amount, more than two decimals, a duplicate id in either file, a missing column or empty
field, or an unreadable file).

The fixture data is synthetic.
