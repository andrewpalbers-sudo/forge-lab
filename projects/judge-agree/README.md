# judge-agree

How far can you trust an LLM judge? Give it the same items a human graded, and this reports how well the two agree beyond chance, where the judge errs (too lenient or too strict), and what pass rate the judge's grades really imply. Built to measure GOALS T3 ("I agree with at least 80% of the Weekly Review's grades") and, later, doc-assistant's faithfulness judge.

```
cd projects/judge-agree
pip install -r requirements.txt
python -m judge_agree tests/fixtures/mixed20.csv            # text report, exits 1 (kappa flagged)
python -m judge_agree tests/fixtures/perfect.csv --json     # full JSON report, exits 0
python -m judge_agree tests/fixtures/apply/labeled.csv --apply-to tests/fixtures/apply/batch.csv   # estimate a new batch
python -m pytest -q          # or, from the repo root: pytest projects/judge-agree -q
```

Options: `--apply-to BATCH`, `--json`, `--seed N` (default 0), `--resamples N` (default 2000). Exit code 0 when kappa is at least 0.61, 1 when the kappa flag is raised, 2 for bad input.

## Input

A CSV with a header row naming the columns `id`, `judge` and `human` (any order or case; extra columns such as notes are ignored). Labels are exactly `PASS` or `FAIL`. A missing or repeated column, an empty or repeated id, any other label (`pass`, `MAYBE`, blank) or a file with no rows exits 2 with the line number; nothing is guessed.

```
id,judge,human
item-01,PASS,PASS
item-02,FAIL,PASS
```

## Report

PASS is the positive class. `tp` = both PASS, `fn` = judge FAIL / human PASS, `fp` = judge PASS / human FAIL, `tn` = both FAIL.

| Metric | Meaning |
|---|---|
| `agreement` | share of items where judge and human match |
| `kappa` | Cohen's kappa: agreement beyond what the two pass rates would give by chance |
| `tpr` | judge's true positive rate: of the items humans passed, the share the judge passed |
| `tnr` | judge's true negative rate: of the items humans failed, the share the judge failed |
| `judge_pass_rate`, `human_pass_rate` | each rater's share of PASS |
| `corrected_pass_rate` | (judge pass rate + TNR - 1) / (TPR + TNR - 1), clipped to 0..1 |

Any metric that would divide by zero is reported as `undefined` (JSON `null`): kappa when both raters used one label only, TPR with no human PASS, TNR with no human FAIL, and the corrected rate whenever TPR + TNR <= 1 (a judge no better than chance can't be corrected). Every metric gets a 95% percentile bootstrap interval from resampling items with replacement; the same seed always gives the same intervals, and `defined` says how many resamples the interval was built from (the text report shows it whenever a metric was undefined in some resamples, so a narrow interval from few resamples isn't mistaken for certainty).

The **kappa flag** is raised when kappa is below 0.61 (below "substantial" agreement) or undefined.

**About the corrected rate.** On the labeled set itself it always equals the human pass rate; that is an identity, not a coincidence. Its use is the next step, `--apply-to`. For the same reason its interval here is just the human pass rate's interval; the `tpr` and `tnr` intervals are the ones that show how much that later estimate can be trusted at this sample size.

## A batch no human graded (`--apply-to`)

`--apply-to batch.csv` (columns `id`, `judge`; same strict rules, a bad file exits 2) takes TPR and TNR from the labeled file and corrects the judge's pass rate on the batch with the formula above. The example: the judge passed 55% of 20 new items, but at TPR 0.9 and TNR 0.8 that implies about 50% truly pass.

The report gains a batch section (JSON key `apply_to`): `observed_pass_rate`, `tpr`, `tnr`, `corrected_pass_rate` and a 95% seeded bootstrap `interval`, with `defined` counting the resamples that gave a rate. Each resample redraws both the labeled set and the batch, so the interval includes the uncertainty in TPR and TNR; in the example it runs from 0.000 to 0.873, which says 30 labeled items are too few to trust the 50%. When TPR + TNR <= 1 the rate is `undefined` and no interval is given.

The estimate assumes the judge errs on the batch as often as it did on the labeled set, so label a random sample of the same kind of items. The exit code still reflects only the kappa flag.

All fixtures are synthetic.
