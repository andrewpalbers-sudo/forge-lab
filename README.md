# forge-lab

An autonomous build system: three scheduled Claude agents that find, build, verify and merge software every night, coordinated only through git.

- **Scout** reads goals, past lessons and the week's AI news, scores ideas (fit, verifiability, size, portfolio signal) and keeps a ready queue of tasks, each with an offline Done check.
- **Builder** takes the best ready task, builds it test-first on a branch, gets a fresh-context review, and opens a pull request with its check output.
- **Gatekeeper** re-verifies every pull request from scratch (tests, the task's Done check, a blind review, and `scripts/forge_check.py`, a mechanical gate for protected paths, diff size, secrets and personal data), then merges or sends it back with a numbered fix list. After two failed rounds it escalates to a human.

Design rules: agents coordinate through files, never chat; hard limits live in code and permissions, not prompts; nothing merges without independent verification; every failure becomes a lesson the next run reads. A `FORGE_PAUSE` file stops everything.

Projects built by the system live in `projects/`. The protocol is in [FORGE.md](FORGE.md); the run log is in [PROGRESS.md](PROGRESS.md).

_Bootstrap pending: merge the forge/bootstrap PR to activate Forge._
