# forge-lab

Control plane for Forge (see FORGE.md) plus one folder per project under `projects/<name>/`.

- Root tests: `pytest -q tests`. A project's tests: `pytest -q projects/<name>`. CI runs both.
- Each project has its own README.md and requirements.txt; keep projects independent of each other.
- Tests run offline with fake LLM clients; never call a real API in tests.
- Agents follow FORGE.md, work on `loop/` or `scout/` branches, and never push to main.
- Keep functions small and typed; Python 3.12.
