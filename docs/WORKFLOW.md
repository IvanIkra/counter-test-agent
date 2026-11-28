# Team workflow

Counter-tests must come out of the system (Qwen + our harness), never be written by hand.
The final runs only the system on closed problems, so every improvement has to be generic.

## Roles and file ownership

Two roles. Each role owns its files; ask the owner before changing someone else's file.
`docs/EXPERIMENTS.md` is shared: the operator writes hypotheses, both fill in results.

| Role | Owns | Does |
|------|------|------|
| System & operator | `hacker/*` except the files of the other role, `docs/LOG_FORMAT.md`, `docs/BUGS.md` | Runs the system: the **only** machine that calls the model and submits. Improves strategies and prompts generically, rehearses the final, keeps the log format documented. |
| Report & defense | `hacker/report.py`, `hacker/bench.py`, `hacker/probes.py`, `tests/` (including the `tests/bench/` problems), `docs/` (other files), `README.md` | Builds the per-strategy report from the log, checks the system from a clean checkout, prepares the defense. |

## How the two parts fit together

- **Contract:** the system writes `work/log.jsonl`, the report reads it. Its format is
  `docs/LOG_FORMAT.md`. Whoever changes an event updates that file and
  `tests/sample_log.jsonl` in the same commit.
- **CI** (`.github/workflows/ci.yml`) runs on every push to `main`: compile, CLI smoke test and
  `tests/check_log_format.py`, which fails if the code writes an undocumented event. Once the
  report exists it also runs on the sample log. Keep CI green; fix a red build before anything else.
- **Library hand-off:** `hacker/probes.py` is a pure-function library (no model calls) with the
  signatures fixed in its issue; the operator wires it into `hacker/pipeline.py`. Change a
  signature only after agreeing in the issue.
- **Benchmark:** harness changes are measured on `tests/bench/` (made-up problems the system has
  never seen), scored by `python3 -m hacker bench` against reference validators, not on the
  online problems, which are already solved.
- **Tasks** live in GitHub Issues, one per deliverable, with an owner and a "done when" list.
  Close them from the commit: `Closes #N`.
- **Hand-offs:** the operator shares the real log as an archive (`work-share.zip`, see the
  team notes) after each rehearsal run; the report is checked on it, not only on the sample.
  `docs/BUGS.md` (bug classes the system finds badly) feeds the presentation.

## Loop (every 30–60 min)

1. Operator: `python3 -m hacker status`, posts the grid and token usage to the team chat.
2. Operator: picks surviving solutions, writes a hypothesis into `docs/EXPERIMENTS.md`,
   pushes a small generic change, reruns only the unhacked groups.
3. Report & defense: records the outcome (new hacks, tokens, time) and refreshes the report.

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

Planned, not used: the team did not qualify for the final.


1. Put the new archive into `tasks/` (same layout as the online stage).
   Run every command below through `uv run` (e.g. `uv run python -m hacker fetch`): the pinned Python
   also runs the Python solutions, which keeps local timings comparable.
2. `python3 -m hacker fetch` (limits), then `python3 -m hacker run --no-submit` and `python3 -m hacker watch`.
3. Watch `status`; tune budgets and rerun survivors, never tests.
4. After the first TL verdicts, `python3 -m hacker tlcal` re-estimates the judge speed per language
   (`work/tl_calibration.json`); without it the factors from the online stage are used. Factors are
   rescaled to the machine automatically (benchmark at the start of `run`); a `warn` in the log means
   the machine is much slower than the reference (check power mode, close heavy apps).
