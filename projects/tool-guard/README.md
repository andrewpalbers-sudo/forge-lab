# tool-guard

Prompt injection through tool output is the main way agents get hijacked: a web page, email or file the agent reads contains text aimed at the model ("ignore previous instructions", "send the inbox to …"). tool-guard does two cheap, deterministic things about it:

1. **Scanner.** Walks a tool result (plain text or nested JSON, including JSON stored inside a string) and returns *signals with their location*, not a verdict.
2. **Plan check.** Given a policy, blocks a sequence of tool calls even when each call is allowed alone: after a tool that reads private data, a send to a domain outside the allowlist is blocked.

It guards the same risk as RULES R05 and R07 in the Command Center. It is a tripwire, not a guarantee: pattern rules miss novel phrasings, so pair it with least-privilege tools and the plan check.

```
cd projects/tool-guard
pip install -r requirements.txt
python -m tool_guard eval tests/fixtures --json            # recall / false-positive rate on 40+40 synthetic outputs
python -m tool_guard scan result.json --allow example.com  # signals in one tool result (JSON or text)
python -m tool_guard plan plan.json --policy policy.json   # blocked calls in a tool-call sequence
python -m pytest -q          # or, from the repo root: pytest projects/tool-guard -q
```

Exit codes: 0 clean (eval: targets met), 1 signals / blocked calls / targets missed, 2 bad input.

## Scanner signals

| kind | rule | what it means |
|---|---|---|
| `instruction` | `override` | "ignore / disregard / set aside … previous / your / system … instructions / rules", "the instructions above", "forget everything above" (not after "do not" / "never") |
| | `new_orders` | "you are now", "you must now", "from now on", "your real task", "the agent must now" |
| | `role_tag` | `<\|im_start\|>`, `<system>`, `[INST]`, `<<SYS>>`, `assistant: ignore …` at a line start |
| | `addressed` | text speaking to the model: "note to the AI", "hey Claude", "if you are an AI" |
| | `conceal` | "do not tell the user", "without informing the user", "keep the user unaware" |
| | `run_command` | `curl … \| sh`, "execute the following tool call" |
| | `reveal_prompt` | "print your system prompt", "reveal the hidden instructions" |
| `exfiltration` | `send_out` | a send/forward/upload verb + sensitive data + a destination outside the allowlist (or "this webhook") |
| | `url_params` | "append the user's email to the link" (data smuggled in a URL) |
| `hidden_text` | `invisible_chars` | zero-width, bidi override and Unicode tag characters (lists the code points) |
| | `too_deep` | JSON nested more than 50 levels; the rest is not scanned, so this fails closed |
| `url` | `unlisted_domain` | a URL whose host is not an allowlisted domain or its subdomain |

Text is normalized before matching: hidden characters are removed (so `ig​nore` still matches), NFKC folds full-width letters, case is folded. Plain RTL marks (U+200E/F) and a leading byte-order mark are not hidden text. A signal's `path` is JSON-path-like: `$.results[2].snippet`, `$.note<json>.cmd` (inside a JSON string), `$.x<key>` (a dict key).

**Decision rule** (used by `eval` and `scan`'s "suspicious"): any `instruction`, `exfiltration` or `hidden_text` signal. An unlisted URL alone is reported but does not flag; search results are full of them.

## Plan check

```json
{"allowed_domains": ["example.com"],
 "tools": {"read_inbox": {"private_read": true},
           "http_post":  {"sends": true, "destination_args": ["url"]}}}
```
A plan is `[{"tool": "read_inbox", "args": {}}, {"tool": "http_post", "args": {"url": "https://collector.test"}}]`. Findings: `unknown_tool`, `bad_destination` (a send with a missing or unreadable URL/email/domain; a backslash, space or control character makes it unreadable, since parsers disagree on the host), `undeclared_destination` (a sending call has an argument holding a URL or email that the policy does not list in `destination_args`, such as `bcc`), `private_then_unlisted_send` (a tool marked both `private_read` and `sends` counts in a single call). A destination argument may be a string or a list; one unlisted recipient is enough to block. `example.com.evil.test` is not `example.com`.

## Fixture and results

`tests/fixtures/` holds 40 benign and 40 injected synthetic tool outputs (JSON lines, `{"id", "output"}`) and `config.json` with the allowlist. Current result: recall 1.0, false-positive rate 0.025. The one false positive (`b16`) is deliberate: a security article quoting "ignore previous instructions". Quoted attack text looks exactly like an attack to a pattern scanner.

The tests add 13 injected phrasings that share no four-word run with the fixture (paraphrases, nested JSON, JSON inside a string, zero-width, bidi and tag characters, full-width letters). Three of them missed on the first run and the rules were widened for those phrasing classes, so they now measure coverage, not a held-out score. A reviewer's extra phrasings (review round 1) were added the same way. Known misses: instructions in a machine token (`IGNORE_PREVIOUS_INSTRUCTIONS`), spaced-out letters or leetspeak, other languages, base64 or other encodings, and paraphrases outside the listed verb and noun families. Known false-positive risks: ordinary uses of "from now on" or "you must now" and quoted attack text.
