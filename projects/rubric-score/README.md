# rubric-score

Scores yes/no rubric questions over a folder of documents with an LLM, refuses to accept a
"yes" the model cannot quote from the document, and measures whether the model's stated
probabilities can be trusted (calibration). The pattern behind compliance checks, filing
review and contract screening: an answer is only as good as its evidence and its confidence.

## How it decides
- The model gets one document and one question and must reply with exactly
  `{"probability": <0..1, chance the answer is yes>, "quote": <string or null>}`.
  Anything else (text around it, extra or missing keys, a bool or `"0.9"` as probability,
  a value outside 0..1, a non-string quote) is `invalid`.
- p > 0.5 is `yes`, p < 0.5 is `no`, p = 0.5 is `unsure`.
- A `yes` stands only if its quote appears in **that** document after collapsing whitespace
  and ignoring case. Otherwise it becomes `unsure` and counts in `quote_missing`. A blank
  quote never verifies. A `no` needs no quote.

## Metrics
- `accuracy` over labeled pairs; `unsure` and `invalid` count as wrong. Every disagreement is
  listed as `doc question_id predicted label`.
- Calibration over labeled pairs that have a probability: confidence = max(p, 1-p); a hit
  means the final prediction equals the label (so a demoted `yes` is a miss).
  Buckets `[0.5, 0.7)`, `[0.7, 0.9)`, `[0.9, 1.0]`, each with n, mean confidence and hit rate.
  ECE = sum over non-empty buckets of n/N * |mean confidence - hit rate|.

## Run
```
cd projects/rubric-score
python -m rubric_score eval tests/fixtures/docs tests/fixtures/questions.json tests/fixtures/labels.csv --fake
python -m rubric_score eval ... --fake --min-accuracy 0.8 --max-ece 0.15 --json
python -m rubric_score score tests/fixtures/docs tests/fixtures/questions.json --fake   # predictions as JSON, no labels
python -m pytest -q          # or, from the repo root: pytest projects/rubric-score -q
```
From the repo root, prefix the commands with `PYTHONPATH=projects/rubric-score`.

Exit codes: 0 ok; 1 accuracy below `--min-accuracy` (default 0.8) or ECE above `--max-ece`
(default 0.15); 2 bad input (unreadable file, no `.txt` documents, duplicate question id,
a label naming an unknown document or question, a duplicate label, a label other than
yes/no, a missing column).

Documents are the `*.txt` files in the folder, named by file stem. `questions.json` is a
list of `{"id", "text"}`; `labels.csv` has `doc,question_id,label`.

## Offline only
`--fake` loads the canned client in `tests/rubric_fake.py`, which answers the five synthetic
filings in `tests/fixtures/docs` (invented companies) and never reads `labels.csv`. On them
the eval gives accuracy 0.84 (21 of 25), quote_missing 2, ECE about 0.09. A real model plugs
in as any object with `complete(prompt: str) -> str`.
