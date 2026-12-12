# forge-queue

Forge's three agents each had to work out by hand which task comes next: which tasks are done, which are blocked, which already have a PR, and how ties break. This tool computes it from the TASK.md files and a saved PR list, and lints every open task against FORGE.md's task format, so a malformed task is caught instead of silently skipped.

```
cd projects/forge-queue
pip install -r requirements.txt
python -m forge_queue ready --tasks tests/fixtures/forge-lab/TASK.md --tasks tests/fixtures/doc-assistant/TASK.md --prs tests/fixtures/prs.json
python -m forge_queue ready ... --json        # the same, as JSON
python -m forge_queue lint --tasks tests/fixtures/forge-lab/TASK.md --prs tests/fixtures/prs.json   # exits 1 on errors
python -m pytest -q          # or, from the repo root: pytest projects/forge-queue -q
```

For the live queue, save each repo's PR list first (the tool itself never touches the network):

```
gh api --paginate --slurp "repos/<owner>/forge-lab/pulls?state=all&per_page=100" > prs-forge-lab.json
gh api --paginate --slurp "repos/<owner>/doc-assistant/pulls?state=all&per_page=100" > prs-doc-assistant.json
python -m forge_queue ready --tasks ../forge-lab/TASK.md --tasks ../doc-assistant/TASK.md \
    --prs prs-forge-lab.json --prs prs-doc-assistant.json
```

`--tasks` and `--prs` repeat. A task file's repo name is the folder holding it (a repo checkout); write `--tasks NAME=PATH` to set it. Exit codes: `ready` 0; `lint` 0 clean, 1 with errors; both 2 for an unreadable file or a malformed PR list.

## Rules (FORGE.md Builder protocol, step 2c)

- **Done** means a merged PR titled `[loop] <ID>:`. The checkbox is ignored: a checked task with no merged PR is not done (and is listed as a warning). `[loop] T1:` never counts for `T10`.
- **Ready** means not done, no lint errors, every `Blocked by` ID done, and no open PR for the task, draft or not. An open PR belongs to a task by its title (`[loop] <ID>...` or `[loop] BLOCKED <ID>`) or its branch (`loop/<ID>-...`).
- **Order**: highest Score first; equal scores go first to the repo that did *not* get the most recent merged `[loop]` PR (by `merged_at`); then file and line order.
- A claimed branch with no PR yet is invisible here (the tool reads PRs, not branches); the Builder's `git ls-remote` claim check still applies.

## Lint (tasks not yet done)

| Error | Rule |
|---|---|
| `task line has no '**<ID> <name>.**' head` | every `- [ ]` line starts with a bold ID and name |
| `ID X is used by n tasks` | IDs are unique across all the files given |
| `no Done check` | a `Done check:` line with text |
| `no Score line`, `Score ... is not ...`, `Score has n parts` | `Score: a+b+c+d = total`, four parts |
| `Score parts [...] must each be 1-3` | each part 1 to 3 |
| `Score parts add up to x, not the stated total y` | the total is the sum |
| `Score n is below 8` | below 8 belongs in BACKLOG.md |
| `no Blocked by line`, `Blocked by '...' is not ...` | `none` or comma-separated IDs |
| `Blocked by names X, which is in no TASK.md and has no merged PR` | blockers must exist |

Tasks already done are not linted, so tasks written before Score lines existed don't produce noise. The format patterns are constants at the top of `forge_queue/tasks.py` and `forge_queue/prs.py`. All fixtures are synthetic.
