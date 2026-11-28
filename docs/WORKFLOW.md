# Team workflow

Counter-tests must come out of the system (Qwen + our harness), never be written by hand.
The final runs only the system on closed problems, so every improvement has to be generic.

## Roles and file ownership

Each role owns its files; ask the owner before changing someone else's file.

| Role | Owns | Does |
|------|------|------|
| Operator | `hacker/__main__.py`, `hacker/submit.py`, `hacker/api.py`, `hacker/runner.py` | Runs the system; the **only** machine that calls the model and submits. Watches `status`, fixes harness bugs. |
| Strategies | `hacker/prompts.py`, `hacker/pipeline.py`, `hacker/agent.py` | Finds out why surviving solutions are missed (from `work/log.jsonl` and `work/groups/`), improves prompts and strategies generically. |
| Experiments & defense | `docs/`, `hacker/report.py` | Keeps `docs/EXPERIMENTS.md`, builds per-strategy stats, checks the system runs from a clean checkout, prepares the defense. |

## Loop (every 30–60 min)

1. Operator: `python3 -m hacker status`, posts the grid and token usage to the team chat.
2. Strategies: picks surviving solutions, writes a hypothesis into `docs/EXPERIMENTS.md`,
   pushes a small generic change.
3. Operator: pulls, `python3 -m py_compile hacker/*.py`, reruns only the unhacked groups.
4. Experiments: records the outcome (new hacks, tokens, time).

## Shared limits

- **Model quota per team:** ~500k input + ~500k output tokens per rolling hour, 5M + 5M per stage.
  Only the operator runs the model.
- **Model concurrency:** HTTP 429 `concurrency_limit` above a few parallel requests.
- **Submissions:** one per 30 s per team, at most 3 pending.

## Rules

- Never edit `tasks/` or hand-write `.in` files. Only the pipeline writes `work/candidates/`.
- The team key lives in `.secrets/participant.token` (git-ignored). Never paste it anywhere.
- `tasks/` and `work/` are not in git; the operator shares `work/` as an archive when needed.

## Final day (closed problems, limited time)

1. Put the new archive into `tasks/` (same layout as the online stage).
2. `python3 -m hacker fetch` (limits), then `python3 -m hacker run --no-submit` and `python3 -m hacker watch`.
3. Watch `status`; tune budgets and rerun survivors, never tests.
