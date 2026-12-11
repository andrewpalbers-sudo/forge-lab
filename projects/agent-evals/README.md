# agent-evals

Scores recorded agent runs (messages, tool calls, tool results and a final answer) on four separate layers, so "it called the right tool" can't hide a made-up number or a retry loop.

```
cd projects/agent-evals
pip install -r requirements.txt
python -m agent_evals report tests/fixtures/runs.jsonl          # table plus reasons
python -m agent_evals report tests/fixtures/runs.jsonl --json   # per-run, per-layer scores and a summary
python -m pytest -q          # or, from the repo root: pytest projects/agent-evals -q
```

Exit code 0 when every run passes every layer, 1 when any run fails one, 2 for bad input.

## Layers

| Layer | Passes when | Run score | Summary |
|---|---|---|---|
| selection | the set of tools called equals `expected_tools`; `[]` means no tool should be called | F1 of called vs expected names (1.0 for a correct no-tool run) | micro F1 over all runs |
| arguments | every call names a tool in `tools` and its arguments pass that tool's JSON schema | share of valid calls | share of valid calls over all runs |
| result_use | every number in the final answer appears in some tool result (or in the user's message) | share of supported numbers | pass rate over runs whose answer has numbers |
| recovery | after a tool error, (a) retry turns after consecutive all-failed turns stay within `max_retries` (default 2; parallel calls in one message are one attempt), (b) an identical call that failed is repeated at most `max_retries` times in the whole run, even with other calls in between, and (c) the run still ends with an answer | 1 or 0 | pass rate over runs with an error |

A layer that doesn't apply (no calls, no numbers, no errors) scores `null` and passes. Numbers compare by value, so `$1,200`, `1200` and `1200.00` match, and `45%` also matches `0.45`; thousands groups must be three digits, and tool results are also read with commas as separators so `[950,950]` holds 950. Identifiers like `4B` or `c1` are not numbers, and neither is a number glued to a unit (`99mph`), which result use therefore can't check. Recovery accepts a changed retry, a fallback to another tool, or stopping with an answer; identical retries are allowed inside the limit (a timeout may clear) but are named in the reasons.

The schema check is a small built-in subset of JSON Schema (type or a list of types, properties, required, additionalProperties false or a schema, enum, minimum/maximum, minLength/maxLength, items, boolean schemas), so there are no dependencies. Arguments must be a JSON object, not a JSON-encoded string.

## Run format

One JSON object per line. Every tool call needs a unique string id and exactly one result, or the file is rejected (exit 2) rather than mis-scored; see `agent_evals/run.py` for the full shape and `tests/fixtures/runs.jsonl` for eight synthetic examples (clean, an invented number, an over-eager tool call, a correct no-tool answer, a retry loop, recovery with new arguments, a fallback, bad arguments). The final answer is the last assistant message without tool calls.

Limits: commas are ambiguous (`1,200` or a list `1,200`), so a tool result "balance 1,200" also makes 1 and 200 count as known; result use leans toward passing there. Result use checks numbers only, not claims in words; a number the agent computed correctly (a sum of two results) counts as unsupported unless a tool returned it.
