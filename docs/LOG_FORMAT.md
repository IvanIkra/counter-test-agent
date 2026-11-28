# Event log format (`work/log.jsonl`)

This is the contract between the system (`hacker/*`, which writes the log) and the report
(`hacker/report.py`, which reads it). If you add, rename or change an event, update this file in
the same commit. CI fails when `hacker/*.py` writes an event name that is not listed here.

A made-up example log for tests lives in `tests/sample_log.jsonl`.

## Record shape

One JSON object per line, appended by `hacker/log.py:log_event`:

```json
{"ts": "2026-01-01 12:00:00", "event": "FOUND", "id": "4-2", "verdict": "WA", "strategy": "stress:small", "bytes": 17}
```

- `ts`: local time of the machine that ran the system, `YYYY-MM-DD HH:MM:SS`, no timezone.
- `event`: event name (table below). Other keys depend on the event.
- **Legacy records:** a few early records have no `event` key and use `kind` as the event name.
  Rule: `name = rec.get("event") or rec.get("kind")`. Note that `artifact` records also carry a
  `kind` field (`validator` / `checker` / `gen`), which is not the event name.
- The file is append-only across many runs and has **no run id**. Several runs (and restarts)
  are mixed in one file; split them by time if you need per-run numbers.
- Skip lines that are not valid JSON (a run killed mid-write can leave half a line).

## Identifiers

- `group`: problem number as a string, `"1"` ... `"10"`.
- `id`: wrong solution `"<group>-<k>"`, for example `"4-2"`.
- `tag` (model calls): `"<group>:<artifact>"` for per-problem artifacts
  (`validator`, `validator_arbiter`, `checker`, `checker_repair`, `gen`, `gen_repair`) or `"<group>-<k>:<strategy>"` for per-solution work
  (`analyze`, `targeted`, `tle`, `tle_repair`, `tle_debug`, `tle_sweep`, `tle_sweep_repair`, `agent`).

## Strategy names

- `FOUND.strategy` is `base` or `base:detail`. The base is the part before the first `:`.
  Seen values: `stress:small|edge|medium`, `targeted:<mode>` (mode may be `None`), `analyze`,
  `tle`, `tle_sweep:(<count>, <size>)`, `cross:<sibling id>`, `slowest`, `pstress`.
- `strategy_miss.strategy` is a bare base name: `stress`, `pstress`, `analyze`, `targeted`,
  `tle`, `tle_sweep`, `agent`.
- `pstress` is the zero-token parallel stress command (`python3 -m hacker stress`).

## Events

### Model calls

| Event | Fields | Meaning |
|-------|--------|---------|
| `llm` | `tag`, `secs`, `prompt_tokens`, `completion_tokens` | One finished model call. Token fields may be `null`: count them as 0. |
| `llm_quota_wait` | `tag` | Quota exhausted (`insufficient_quota`); the client sleeps 60 s and retries. |
| `llm_error` | `tag`, `error`, `attempt` | Network or HTTP error before a retry. |

### Artifacts (per problem)

| Event | Fields | Meaning |
|-------|--------|---------|
| `artifact` | `group`, `kind`, and per kind: validator `role` (`primary` / `alt`, missing in older logs), `attempt`, `accepts_samples`, `bounds` (newer logs: number of statement bounds listed in the prompt, 0 = none found or `HACK_BOUNDS=0`); validator_pair `inputs`, `disagreements`, `oracle_invalid`, `asked`, `score_primary`, `score_alt`, `chosen` (which validator stays active after the two were compared); checker `unique` (true = no checker needed) or `attempt`, `self_check`, `mutants`, `mutants_rejected_share` (newer logs: share of mutated author outputs the checker rejected; below 0.75 fails the self-check), or `reused`, `self_check`, or `fallback`, `self_check`, `mutants_rejected_share` (no checker passed, the least lenient one is used); checker_audit `inputs`, `mutants`, `mutants_rejected_share`, `repaired` (mutation test on generated inputs after the generators exist, one repair attempt); gen `attempt`, `repair`, `valid_of_10` | One artifact attempt and its self-check result. |
| `artifact_missing` | `group`, `kind`, optional `forced` | No working artifact after all attempts. `forced` checker missing means WA verdicts are not trusted for this problem. |
| `build_error` | `group`, `step` (`validator`, `validator_alt`, `checker`, `gen`, `validator_pair`, `checker_audit`), `error`, `retry` | An artifact step raised (usually the model is unreachable). `retry` true = wait 60 s and run the step again (bounded by the per-solution budget, at most 900 s); false = gave up or the step is optional. A build that gave up is not saved, and without a checker WA is not trusted. |
| `artifacts_reused` | `group`, `gens`, `checker` | Artifacts loaded from an earlier run, no model calls. |
| `validator_dispute` | `group`, `valid`, `bytes` | A candidate accepted by the active validator was rejected by the other one; `valid` is the arbiter's answer (false = the candidate was dropped). At most 5 per problem and run. |
| `warn` | `group`, `msg` | For example the author's output differs from the sample (several answers possible). |

### Search (per wrong solution)

| Event | Fields | Meaning |
|-------|--------|---------|
| `FOUND` | `id`, `verdict`, `strategy`, `bytes` | A strategy found a valid input on which the solution fails locally. `verdict` is `WA`, `RE`, `TL(<secs>s)` or `TL?(local <secs>s)` (slowest fallback). **Not a hack yet**: see below. |
| `strategy_miss` | `id`, `strategy`, plus `tests` (stress, analyze) or `gen_status` (tle, tle_sweep) or `best_secs`, `best_point` (tle_sweep) | A strategy finished without a find. |
| `sweep_point` | `id`, `count`, `size`, `secs`, `bytes` | One point of the `tle_sweep` grid and its local running time. |
| `agent_step` | `id`, `step`, `tool`, `fails` | One tool call of the agent strategy. |
| `agent_error` | `id`, `error` | The agent strategy crashed. |
| `strategy_error` | `id`, `strategy`, `error` | A strategy raised (model unreachable after the client's retries, or a bug); the round counts as a miss and the attack goes on. `strategy` can also be `slowest` (the long-shot offer at the end). |
| `attack_done` | `id`, `hacked`, `rounds`, `secs`, `oracle_rejects` (newer logs) | End of the search for one solution in one run. `secs` is the search time in that run; `oracle_rejects` counts inputs the validator accepted but the author solution crashed or hung on (a sign of a lax validator). |
| `verify_ok` | `id`, `verdict` | `hacker verify`: a stored candidate still fails. |
| `verify_drop` | `id`, `old` | `hacker verify`: a stored candidate no longer fails (for example noisy TL) and was moved to `work/discarded/`. |
| `task_error` | `group`, `error` | The run for one problem crashed (for example a compile error). |
| `info` | `msg` | Free-form progress message. |
| `machine_bench` | `bench`, `speed_vs_ref` | Start of `run` / `stress` / `verify` and `tlcal`: benchmark seconds of this machine per key (`cpp17`, `python3`, `python3_bigint`) and its speed vs the TL reference machine per language (> 1 = faster). TL factors and the local times of later FOUND records are rescaled by it. |

### Submissions

| Event | Fields | Meaning |
|-------|--------|---------|
| `submitted` | `ids`, `sub_id`, `raw` | A ZIP with candidates for `ids` was uploaded. |
| `judged` | `sub_id`, `raw` | Final judge answer for a submission. |
| `CONFIRMED` | `id` | The judge counted the hack. |
| `REJECTED` | `id` | The judge did not count the hack; the solution goes back to the search. |
| `submit_error` | `error` | Upload failed; retried later. |
| `status_error` | `error` | Polling the verdict failed; retried. |
| `progress_error` | `error` | Reading the team's progress from the server failed. |
| `fetch_retry` | `id`, `error` | `hacker fetch` retries one problem. |
| `fetched` | `count` | `hacker fetch` saved the limits of `count` problems. |

`raw` is the server answer **cut to 400 (`submitted`) or 600 (`judged`) characters**. Do not parse it.

## Rules for the report

- **Which solutions are hacked:** `work/state.json` (`confirmed`) is the authority. The log can
  miss `CONFIRMED` events (early runs, confirmations synced from the server's progress).
- **Which strategy hacked a solution:** the last `FOUND` for that `id` before the first
  `submitted` event whose `ids` contain it and that was followed by its `CONFIRMED`. The same
  strategy is also stored in `work/candidates/<id>.json` (field `strategy`) while the candidate
  is pending. Count each solution once (first confirmed hack).
- **Model cost per strategy:** group `llm` records by the part of `tag` after `:` and strip the
  `_repair` / `_debug` suffix to get the base strategy; artifacts (`validator`, `checker`, `gen`)
  are a shared per-problem cost.
- **Time to hack:** `attack_done.secs` for runs with `hacked: true`, or the gap between the first
  record of a run and the `FOUND`.
