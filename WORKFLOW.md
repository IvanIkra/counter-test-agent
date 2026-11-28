# Team workflow

Three people, each with a coding agent. The agents build and improve **the system**;
counter-tests must come out of the system (Qwen + our harness), never written by hand
or by our own agents. The final runs only our system on closed problems, so every
improvement has to be generic, not task-specific.

## Roles and file ownership

Each role owns its files, so agents never overwrite each other's work.
If you need a change in someone else's file, ask the owner.

| Role | Person | Owns | Does |
|------|--------|------|------|
| Operator | A | `hacker/__main__.py`, `hacker/submit.py`, `hacker/api.py`, `hacker/runner.py` | Runs the system, the **only** machine that submits, watches `status`, fixes harness bugs (compilers, timeouts, comparison). |
| Strategies | B | `hacker/prompts.py`, `hacker/pipeline.py` | Reads `work/log.jsonl` for solutions that survive, finds out *why* the system misses them, and improves prompts and strategies in a generic way. Tests with `--no-submit`. |
| Experiments & defense | C | `docs/`, `hacker/report.py` | Keeps `docs/EXPERIMENTS.md` (hypothesis, change, result), builds per-strategy stats from the log, checks the system runs from a clean checkout following README, prepares the defense. |

## Loop (every 30–60 min)

1. A: `python3 -m hacker status` and post the grid in the team chat.
2. B: picks surviving solutions, looks at `work/groups/<g>/` artifacts and the log, writes the
   hypothesis into `docs/EXPERIMENTS.md` *before* changing code.
3. B: tests the change on the affected groups: `python3 -m hacker run --groups 3,8 --no-submit`.
4. A: pulls the change and reruns; submission happens from A's machine only.
5. C: records the outcome (what changed, how many new hacks, how long it took).

## Rules

- One submitter. The server allows one upload per 30 s for the whole team and 3 pending.
- One shared model quota. All three of us use the same key, so we share the model's limit on
  simultaneous generations (HTTP 429 `concurrency_limit`). While the main run is going, debug runs
  use `LLM_PARALLEL=1` and only the groups being debugged.
- Everyone downloads the problem archive from the cabinet into `tasks/` (it is not in git).
- Never edit files in `tasks/` or hand-write `.in` files. Only the pipeline writes `work/candidates/`.
- Every prompt or strategy change gets a line in `docs/EXPERIMENTS.md`.
- Secrets live in `.secrets/participant.token` (git-ignored). Never paste the key into chats or code.
- Commit small and often; run `python3 -m hacker run --groups 2 --no-submit --budget 60` before pushing.

## Final day (closed problems, limited time)

1. Put the new archive into `tasks/` (same layout as the online stage).
2. `python3 -m hacker fetch` (limits) then `python3 -m hacker run` (search + submit).
3. Watch `status`; B and C look at the survivors in the log and tune budgets, not tests.
