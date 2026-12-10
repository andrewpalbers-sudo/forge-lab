# Progress log (forge-lab)

Newest last. Every Builder run reads Lessons and the last 3 entries first.

## Lessons
- Before writing a Done-check test, run it against the old code; if it already passes, find the real gap and test that too.
- When parsing LLM output into a metric, require the exact format and treat anything else as invalid; test negations ("NOT X").
- To prove "unchanged when off", leave the old path untouched and diff exact outputs before and after.
- Check new test names for collisions; a duplicate name silently hides the older test.
- The repos are public: fixtures are synthetic, never real inbox, calendar or employer data.
- Build PRs never edit TASK.md, PROGRESS.md or BACKLOG.md; the run entry goes in one new file, `progress/<date>-<ID>.md` (the Gatekeeper rejected doc-assistant #3 and #4 for this; forge_check does not catch it).

## 2026-12-10 - SETUP - DONE
Forge control plane created by Claude in chat with Andrew: FORGE.md, forge_check.py (9 tests), CI, TASK.md with F1-F3, BACKLOG.md.
