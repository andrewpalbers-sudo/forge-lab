# trace-sum

Summarizes agent trace spans: for each tool or step, how often it ran, how often it failed and how long it took, plus the slowest spans. `--max-error-rate` turns it into a gate for CI or a nightly eval.

```
cd projects/trace-sum
pip install -r requirements.txt
python -m trace_sum summarize tests/fixtures/agent_run.jsonl
python -m trace_sum summarize tests/fixtures/agent_run.jsonl --slowest 5 --max-error-rate 0.25 --json
python -m pytest -q          # or, from the repo root: pytest projects/trace-sum -q
```

## Input

JSONL, one span per non-blank line (blank lines are skipped, but still count for line numbers):

```
{"trace_id": "run-001", "span_id": "s1", "name": "llm_call", "start_ms": 0, "end_ms": 1200, "status": "ok"}
```

| Field | Rule |
|---|---|
| `trace_id`, `span_id` | non-empty strings; a (trace_id, span_id) pair appears once |
| `name` | non-empty string: the tool or step |
| `start_ms`, `end_ms` | integers (not booleans, not `100.0`) from -10^15 to 10^15, `end_ms >= start_ms`; zero duration is fine. The bound keeps every median exact in `--json`. |
| `status` | exactly `ok` or `error` |

Other fields are ignored. A file may start with a UTF-8 BOM. Strings with an unpaired surrogate (`\ud800`) are rejected.

## Output

One row per `name`, sorted by name: `calls`, `errors`, `error_rate` (errors / calls, 3 decimals), `median_ms` (the mean of the two middle durations when the count is even, 1 decimal) and `max_ms`. Then the `--slowest` N spans (default 3), longest first, ties by `span_id` and then `trace_id`. Rounding is half up and exact (1/16 prints `0.063`). Control characters (C0, DEL, C1) and U+2028/U+2029 in names and ids print as `\xNN` or `\uNNNN`, so a name can't add a line or send a terminal escape. On a non-UTF-8 terminal other characters print backslash-escaped instead of crashing. If the reader closes the pipe early (`| head`), the exit code still reports the gate. `--json` prints the same numbers.

## Exit codes

- `0`: summary printed, no name over the limit.
- `1`: with `--max-error-rate R`, some name's exact error rate is strictly greater than R. The limit compares the exact fraction, so 1 error in 3 calls (printed `0.333`) is over `0.333`. The names over the limit are listed last, with R as you typed it.
- `2`: bad input, with the line number: invalid JSON, a duplicate key in one object, `NaN` or `Infinity`, JSON nested too deeply, a line that is not an object, a missing, empty or wrongly typed field, `end_ms < start_ms`, a status other than `ok` or `error`, a duplicate (trace_id, span_id), no spans at all, an unreadable or non-UTF-8 file. Also `R` that is not a plain decimal from 0 to 1 (`nan`, `1/2`, `0x1` and `1e9999` are rejected; at most 30 digits on each side of the point and a 3-digit exponent) and `--slowest` below 1.

All fixtures are synthetic.
