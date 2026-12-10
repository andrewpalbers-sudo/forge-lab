# pm-triage

First prototype of an AI back office for small property-management firms. Maintenance requests arrive by email, SMS or web form; each is normalized into one ticket schema, classified for **category** and **urgency** by an LLM behind an interface, and then passed through a rules layer that forces `emergency` on safety keywords (gas, carbon monoxide, fire, flood, no heat) whatever the model said.

```
cd projects/pm-triage
pip install -r requirements.txt
python -m pm_triage eval --fake             # metrics on the 60 labeled synthetic tickets
python -m pm_triage eval --fake --json
python -m pm_triage triage requests.jsonl --fake [--json]
python -m pytest -q                         # or, from the repo root: pytest projects/pm-triage -q
```

Exit code 0 on success, 2 on bad input or when `--fake` is missing (no real model client ships yet).

## Pieces

| Module | Job |
|---|---|
| `normalize.py` | email (`Subject`/`From`/`Unit` headers + body), SMS (`Unit 4B: ...`) and form (`fields`) records → `Ticket(id, channel, unit, contact, text)` |
| `classifier.py` | `LLMClient` protocol (`complete(prompt) -> str`), the prompt, a strict reply parser and `FakeLLM` |
| `rules.py` | safety patterns; a match escalates to `emergency` |
| `triage.py` | model result + rules → `TriageResult` (keeps `model_urgency` and `rule_hits` for audit) |
| `evaluate.py` | category accuracy, urgency accuracy, emergency recall (with and without rules), rule false alarms |

**Strict parsing.** The model must reply with exactly `{"category": ..., "urgency": ...}` using the known labels. Anything else (extra text, unknown label, wrong case, extra keys, a client error) becomes `other` / `urgent` with `needs_review: true`, so a bad reply can only send a ticket to a human, never quietly downgrade it.

**Rules are conservative.** A negated mention ("no gas smell now") still escalates: a false alarm costs a call, a missed gas leak costs far more. Equipment named after a hazard ("smoke alarm chirping", "fire extinguisher expired", "gas stove igniter", "heat lamp") does not escalate; any carbon monoxide alarm does, chirping or not. Bare `CO` must be upper case and not `CO-OP` or `CO.`. The model can still call an emergency the rules don't cover (a collapsed balcony); rules only raise urgency, never lower it.

## The fake model and the eval

`FakeLLM` guesses from keywords and never answers `emergency`: it plays a model that under-calls urgency. `eval --fake` therefore shows the model alone at emergency recall 0.0 and the full pipeline at 1.0, which is the point of the rules layer. `data/tickets.jsonl` holds 60 synthetic tickets (14 emergencies, 20 urgent, 26 routine) across all three channels; every name and address is invented, emails use example.com.

Limits: the fixture's emergencies are all safety-keyword cases (in varied phrasings: "I smelled gas", "a pipe burst", "heat isnt working", "smoke alarms are going off"), so recall 1.0 here says the rules cover those phrasings, not every emergency a tenant can describe. Real accuracy needs a real client and real (consented, anonymized) tickets.
