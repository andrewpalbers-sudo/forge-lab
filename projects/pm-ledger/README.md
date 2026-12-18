# pm-ledger

Month-end rent reconciliation for a small property manager. It matches bank deposits to rent-roll charges and produces each owner's statement: rent collected, management fee at the owner's rate, and net to owner. This is the second pure-code piece of the property-management back office after `pm-triage`.

```
cd projects/pm-ledger
pip install -r requirements.txt
python -m pm_ledger reconcile tests/fixtures/bank.csv --rent-roll tests/fixtures/rent-roll.csv \
    --owners tests/fixtures/owners.csv --month 2026-11 [--json]
python -m pytest -q          # or, from the repo root: pytest projects/pm-ledger -q
```

Exit codes: 0 when everything reconciles, 1 when something needs follow-up (a balance or credit on any charge, an unmatched or ambiguous deposit, or a deposit dated outside the month that names or may name a unit charged this month), 2 for bad input.

## Input (CSV with a header; extra columns are ignored)

| file | columns |
|---|---|
| bank | `deposit_id, date, amount, memo` |
| rent roll | `charge_id, unit, owner_id, due_date, amount` |
| owners | `owner_id, name, fee_rate` (a fraction, `0.08` = 8%) |

Dates are `YYYY-MM-DD`. Amounts are positive with at most 12 digits before the point, at most two decimals and no `$` or thousands separator. The following exit 2 with the file and line number: an empty or repeated id, an unknown owner, a bad amount, date or rate, a missing column or field, or a unit with two charges in the month. Nothing is guessed. Only charges due and deposits dated in `--month` are applied.

## Matching

A deposit points at units by naming them in its memo, as a whole token with case ignored: `ZELLE RENT 4B` names `4B`, and `UNIT 100` does not name `10`. The longest unit wins, so `RENT 10-A` names `10-A`, not `10`. Full dates and `$` amounts are ignored. Deposits are applied in date order, then id order.

| type | meaning |
|---|---|
| `exact` | one deposit paid the charge in full |
| `partial` | one deposit, with a balance left |
| `multiple` | two or more deposits for one charge |
| `split` | one deposit naming several units. When one owner has all of them, it fills each named charge's open balance in `charge_id` order and any excess becomes credit on the last one. When they belong to different owners, it is applied only if the amount equals the named open balances exactly. |
| `overpaid` | paid in full, with tenant credit left over |
| `unpaid` | no money |
| `unmatched_deposit` | the memo names no unit with a charge this month |
| `ambiguous_deposit` | a mention that may be something else: a short date (`RENT 11/2`, `NOV 2`), an amount, a check number, or another unit (`10-B` when only `10` is charged). Also a deposit naming units of different owners whose amount is short of or over what they owe, since how to share it is the tenant's call. Not applied and in no owner's `collected`; `candidate_units` lists the units, and `reason` is `memo` or `split`. |
| `outside_month_deposit` | dated outside `--month`: listed, not applied; `names_unit_this_month` (also true for an ambiguous mention) marks a likely early or late payment |

Write `UNIT 4 11/2` and the deposit goes to unit 4, because a singular label (`UNIT`, `APT`, `SUITE`...) settles which number is the unit. Without one, `RENT 4 11/2` is left for a person when 2 or 11 is also a unit.

Every charge row also carries `balance`, `credit` and a `split` flag, so a split charge that was under- or overpaid still shows it.

## Owner statement

`collected` is every deposit dollar matched to the owner's units this month, including tenant credit. `management_fee = collected x fee_rate`, rounded half-up to the cent. `net_to_owner = collected - fee`. `outstanding` is the unpaid balance on the owner's charges. Ambiguous and unmatched deposits are in no owner's total. A test recomputes each owner's collected total from the bank and rent-roll files alone, and checks that every in-month dollar is either collected once or listed for a person.

Limits: a bare number counts as a unit only after a word like `UNIT` or `RENT`, after `#`, at the start of the memo, or in a list with a clear unit (`2, 4 AND 11`). Any other number that matches a unit makes the deposit ambiguous. Unit names with letters (`4B`) are trusted wherever they stand alone, so avoid naming a unit with a common word. One charge per unit per month (no separate late fees or utilities yet), and units are found from memo text only. Tenant names, amounts and payment references are not used for matching, so a deposit whose memo names no unit is left for a person to match.
