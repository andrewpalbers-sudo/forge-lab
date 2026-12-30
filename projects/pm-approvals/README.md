# pm-approvals

Owner approval drafter with a fact check, part of the property-management back office (after
pm-triage, pm-aging and pm-vendors). When a repair costs more than an owner's approval limit, an
LLM drafts a short request; code then checks every fact before anyone sees it.

A draft is kept (`model`) only if it contains:
- the `job_id` as a whole token (`J1` does not match inside `J12`, and `J12` does not match `J1`);
- the vendor, exactly as in the CSV;
- the estimate and the limit formatted like `$1,250.00`;
- no other dollar amount (`$` + digits, thousands commas, optional `.dd`). An amount equal in
  value to the estimate or limit (`$1250.00`) is allowed. Every `$` must start a readable
  amount: `$1250.5`, `$1,250.00,000`, `$500k`, `$500.00 million`, `$ 900` and `$.99` all fall
  back. The job_id is looked for after amounts are blanked out, so job `500` is not found
  inside `$500.00`.

Anything else (a wrong amount, an extra amount, a missing fact, an empty reply, a client error)
replaces the draft with a fixed template holding the four facts, the description and
`Reply APPROVE <job_id> or DECLINE <job_id>.`, marked `fallback` with every reason.

Nothing is sent: the package imports no networking or mail module (a test scans the imports).

## Usage

```
python -m pm_approvals draft jobs.csv --fake [--json]
```

`jobs.csv` columns: `job_id,owner,vendor,description,estimate,limit`. Amounts are plain dollars
with at most two decimals and no commas (`1250`, `1250.50`). Exit 0 when every job got a request,
2 on bad input: a bad amount, an estimate not above its limit, a duplicate `job_id` or a missing
column (or a file that can't be opened as UTF-8 text). A row missing its estimate or limit cell,
or with extra non-blank fields (an unquoted `1,000` splits in two), counts as a bad amount. So
does broken quoting (a stray or unterminated `"`), because it can shift amounts or swallow the
rows after it. A repeated header column is not an error. Text fields are
taken as written (trimmed); a blank or multi-line field is not an error, but a blank
`job_id` or vendor always sends that row's draft to `fallback`.

Only the canned fake client (`tests/approvals_fake.py`) ships. A real client implements
`LLMClient.complete(prompt: str) -> str`. A draft that also mentions another job's id is not
detected (only a missing fact or an extra amount sends a draft to fallback), and the fallback template is not re-checked, so a
description that itself contains dollar amounts appears in the fallback as written.

## Tests

```
pip install -r requirements.txt
pytest -q
```

All data is synthetic.
