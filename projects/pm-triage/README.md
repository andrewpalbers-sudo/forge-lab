# pm-triage

First prototype of an AI back office for small property-management firms. Maintenance requests arrive by email, SMS or web form; each is normalized into one ticket schema, classified for **category** and **urgency** by an LLM behind an interface, and then passed through a rules layer that forces `emergency` on safety keywords (gas, carbon monoxide, fire, flood, no heat) whatever the model said.

```
cd projects/pm-triage
pip install -r requirements.txt
python -m pm_triage eval --fake             # metrics on the 60 labeled synthetic tickets
python -m pm_triage eval --fake --json
python -m pm_triage triage requests.jsonl --fake [--json]
python -m pm_triage guard tests/fixtures/guard/orders.csv --vendors tests/fixtures/guard/vendors.csv \
    --owners tests/fixtures/guard/owners.csv --as-of 2026-12-10 [--stale-days 7] [--json]
python -m pytest -q                         # or, from the repo root: pytest projects/pm-triage -q
```

Exit code 0 on success, 2 on bad input or when `--fake` is missing from `eval`/`triage` (no real model client ships yet; `guard` needs no model).

## Pieces

| Module | Job |
|---|---|
| `normalize.py` | email (`Subject`/`From`/`Unit` headers + body), SMS (`Unit 4B: ...`) and form (`fields`) records → `Ticket(id, channel, unit, contact, text)` |
| `classifier.py` | `LLMClient` protocol (`complete(prompt) -> str`), the prompt, a strict reply parser and `FakeLLM` |
| `rules.py` | safety patterns; a match escalates to `emergency` |
| `triage.py` | model result + rules → `TriageResult` (keeps `model_urgency` and `rule_hits` for audit) |
| `guard.py` | pre-dispatch checks of work orders against vendor and owner CSVs (below) |
| `evaluate.py` | category accuracy, urgency accuracy, emergency recall (with and without rules), rule false alarms |

**Strict parsing.** The model must reply with exactly `{"category": ..., "urgency": ...}` using the known labels. Anything else (extra text, unknown label, wrong case, extra keys, a client error) becomes `other` / `urgent` with `needs_review: true`, so a bad reply can only send a ticket to a human, never quietly downgrade it.

**Rules are conservative.** A negated mention ("no gas smell now") still escalates: a false alarm costs a call, a missed gas leak costs far more. Equipment named after a hazard ("smoke alarm chirping", "fire extinguisher expired", "gas stove igniter", "heat lamp") does not escalate; any carbon monoxide alarm does, chirping or not. Bare `CO` must be upper case and not `CO-OP` or `CO.`. The model can still call an emergency the rules don't cover (a collapsed balcony); rules only raise urgency, never lower it.

## The fake model and the eval

`FakeLLM` guesses from keywords and never answers `emergency`: it plays a model that under-calls urgency. `eval --fake` therefore shows the model alone at emergency recall 0.0 and the full pipeline at 1.0, which is the point of the rules layer. `data/tickets.jsonl` holds 60 synthetic tickets (14 emergencies, 20 urgent, 26 routine) across all three channels; every name and address is invented, emails use example.com.

Limits: the fixture's emergencies are all safety-keyword cases (in varied phrasings: "I smelled gas", "a pipe burst", "heat isnt working", "smoke alarms are going off"), so recall 1.0 here says the rules cover those phrasings, not every emergency a tenant can describe. Real accuracy needs a real client and real (consented, anonymized) tickets.

## Dispatch guard

`guard` checks each open work order before a vendor is sent, as plain code with exact results, and prints one decision with its reasons per order:

| Decision | When |
|---|---|
| `block` | the vendor is unknown, or its insurance certificate is missing or expired (valid through the expiry date). Emergencies are blocked too: send an insured vendor instead |
| `hold` | the estimate exceeds the owner's approval limit and the order isn't marked `approved=yes`, or the owner is unknown |
| `dispatch` | otherwise; an emergency (the safety rules above, run on the description) is never held for the limit: it goes out with `notify_owner` |
| `closed` | the order's status is closed; nothing is checked |

Any open order older than `--stale-days` (default 7) is flagged `stale` whatever its decision. CSV columns: orders `order_id, owner_id, vendor_id, description, estimate, opened, status, approved`; vendors `vendor_id, name, insurance_expires`; owners `owner_id, name, approval_limit`. A bad date (including an order opened after `--as-of`), amount (plain numbers like `1200`, `1,200.50` or `$900` only), status, empty or duplicate id, or unreadable CSV exits 2 rather than guessing. A blocked emergency is not marked `notify_owner`: the owner is notified when an insured vendor actually goes out. Excel's UTF-8 BOM is accepted.
