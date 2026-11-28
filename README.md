# counter-test-agent

An LLM system that hacks wrong competitive-programming solutions. Given a problem statement, the
author's correct solution and wrong solutions, it finds valid inputs on which each wrong solution
gives a wrong answer, crashes or exceeds the time limit, and submits them to the judge, with no
hand-written tests. Think Codeforces hacks, done by a harness built around a small open model.

Built in one day by team ¿lasos for the Hack Contest of the HSE Faculty of Computer Science and
Avito (November 2026). All model calls go to the contest-provided `Qwen/Qwen3-Coder-Next`
(OpenAI-compatible API).

**Status: finished.** The team reached the maximum score on the online stage but missed the
final on the tie-break, so the project is closed. Work done after the stage is kept and marked as
not measured.

**Qwen writes the tools, the harness proves the hack.** The model never decides that a test works:
an input counts only after a validator accepts it and the wrong solution actually fails against the
author's solution or a checker.

## Result

- **50 / 50** wrong solutions hacked on the online stage (10 problems x 5 wrong solutions).
  Failure types of the confirmed hacks: WA 37, RE 6, TL 7.
- One of the 30 teams (out of 67) that reached the maximum score. Ties were broken by the time of
  the last hack; ours came at 17:38, outside the top-20 cut for the final.
- 731 model calls, 1.44M input + 0.90M output tokens, under a shared quota of ~500k + 500k tokens
  per rolling hour.
- Search time per hacked solution: median 2 s, maximum 1200 s.

Full numbers: [`docs/REPORT.md`](docs/REPORT.md). Per-hack provenance (exact test bytes, sha1):
[`docs/HACKS.md`](docs/HACKS.md). Error analysis: [`docs/BUGS.md`](docs/BUGS.md). Every change
with its hypothesis and measured result: [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).

## Highlights

What produced the 50/50:

- **Self-checked artifacts.** Qwen writes the input validators, output checkers and random
  generators, and each one must pass a self-check before use: a validator accepts every sample, a
  checker accepts the author's output and rejects an empty one, at least 5 of 10 generator outputs
  are valid. A failure goes back to the model with the error message (repair loop).
- **Strategies from cheap to expensive.** `cross` and `stress` use no model tokens and produced 39
  of the 50 hacks; `analyze`, `targeted`, `tle`, `tle_sweep` and the `slowest` fallback handle the
  hard tail.
- **Honest timing.** Slow candidates are re-timed alone under a global lock, so a TL found under
  50 parallel processes does not reach the judge unchecked.
- **Measured, not guessed.** Every step goes to a documented event log
  ([`docs/LOG_FORMAT.md`](docs/LOG_FORMAT.md)), and `report` turns it into per-strategy hacks,
  tokens and time.

Added after the online stage (checked offline only, see the next paragraph):

- Two validators written independently; inputs they disagree on are settled by the author solution,
  then by a Qwen arbiter that must quote an explicit constraint. An input on which the author
  solution crashes or hangs is invalid.
- Checkers must also reject at least 75% of mutated author outputs (`hacker/probes.py`).
- The statement's numeric bounds go into the validator prompt as a hint (`HACK_BOUNDS=0` turns it
  off).
- The judge/local speed factor is calibrated per language from TL verdicts (`tlcal`) and kept in
  reference-machine units through a short benchmark; Python is pinned with uv.
- Model outages: artifact builds wait and retry while the model is unreachable, and a failing
  strategy costs one round instead of the whole solution.
- A held-out benchmark of six made-up problems ([`tests/bench/`](tests/bench/README.md)) is scored
  with reference validators and checkers, so harness changes can be measured on problems the
  system was not tuned on.

The model API closed when the online stage ended, so none of these was ever measured in a real
run, and the benchmark has no baseline score. They are covered by unit tests, offline replays with a
stubbed model and CI (compile, smoke and unit tests on Python 3.14 and 3.11).

## What we learned

From [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md) and [`docs/BUGS.md`](docs/BUGS.md):

- **An easy majority and a hard tail.** Plain random `stress` against the author found 37 hacks.
  Ten solutions took 92% of the per-solution tokens.
- **The blocker was rarely the bug itself.** In 8 of those 10 cases the first obstacle was a broken
  harness artifact: a validator that invented a constraint from the problem's story, one that
  dropped a guarantee (the judge answered INVALID_TEST), a checker that had to re-solve an "any
  optimal answer" problem, generators that could not build valid inputs, or a time limit that local
  timing could not show.
- **The fixes were in the tools around the model, not in the prompts that look for the bug.**
  - A testlib-style checker that reads the optimum from the author's answer passed its self-check on
    the first attempt, after 10 failed attempts of the old kind; 3-3, 3-4 and 3-5 fell within
    minutes.
  - A parametric worst-case sweep (`tle_sweep`) found the last TL: the slowest point of the grid
    was the most queries with the smallest values, not the largest values that Qwen's own worst-case
    generators aimed at. Locally the wrong solution ran ~3.1 s against 0.7 s for the author.
  - Asking for code first instead of an explanation cut average output tokens per `tle` call from
    3326 to 1392 (-58%, on a small sample of calls).
  - A local Python limit on int-to-str conversion gave false RE verdicts that the judge rejected;
    solutions now run with `PYTHONINTMAXSTRDIGITS=0`.
- **Some results were negative.**
  - The tool-calling agent used 25% of all tokens and found no hacks, so it is opt-in
    (`HACK_AGENT=1`).
  - `analyze` (Qwen reads the wrong code and proposes inputs) found 2 hacks in 141 runs.
  - Generator repair was not confirmed by the log: 2 attempts, 0 passed. Task 7 was unblocked by a
    freshly written generator instead.

## Team

- IvanIkra: pipeline and strategies, artifact self-checks, TL calibration, hack passport, CI.
- yps1k: per-strategy report, held-out benchmark and probes, clean-checkout checks, defense
  materials.

## Requirements

- [uv](https://docs.astral.sh/uv/) (recommended), or Python 3.11+. Standard library only, no packages
  to install. uv uses the version pinned in `.python-version` (3.14) both for the system and for the
  Python solutions it runs, so local timings and big-integer behaviour match between machines.
  **Run every command below through `uv run`.**
  Without uv, replace `uv run python` with `python3`, but check the version: some solutions call
  `sys.set_int_max_str_digits`, which the macOS system `python3` (3.9) lacks. `HACK_PYTHON` sets the
  interpreter for the Python solutions; `tests/check_tasks.py` prints which one is used.
- A C++17 compiler (`g++` or `clang++`; a `<bits/stdc++.h>` shim is included for clang).

## Setup

```bash
brew install uv                      # or: curl -LsSf https://astral.sh/uv/install.sh | sh
uv run python --version              # downloads the pinned Python on first use
mkdir -p .secrets && printf '%s' "<team key>" > .secrets/participant.token
uv run python -m hacker fetch        # problem list and limits -> work/problems.json (calls the server)
```

Put the problem archive into `tasks/` (the archive has the problem folders at its root:
`unzip problems.zip -d tasks`):

```
tasks/<g>/statement.md
tasks/<g>/<g>-correct.(py|cpp)
tasks/<g>/<g>-<k>.(py|cpp)
```

## Check the setup (no model, no server)

```bash
uv run python -m py_compile hacker/*.py
uv run python -m hacker --help
uv run python tests/check_tasks.py                                # all solutions in tasks/ on the samples
uv run python tests/check_tasks.py --tasks tests/fixtures/problems # a made-up problem, no archive needed
uv run python tests/check_tasks.py --tasks tests/bench            # the held-out benchmark
```

`check_tasks.py` prints the interpreter, then one line per solution with the result on each sample
(`ok`, `diff`, `RE`, `TL`, or a compile error). It fails if a solution does not build or crashes, or
if the author's solution disagrees with a sample on a problem with a unique answer; wrong solutions
may show `diff`. On `tests/bench` it also checks the reference validators, checkers and `meta.json`.

The same checks run in CI (`.github/workflows/ci.yml`, Python 3.14 and 3.11), plus the unit tests:

```bash
uv run python tests/check_log_format.py   # every logged event is documented in docs/LOG_FORMAT.md
uv run python tests/test_report.py
uv run python tests/test_probes.py
uv run python tests/test_bench.py
```

## Run

`fetch`, `run`, `submit`, `watch` and `status` need the team key and call the contest server
(`status` too, to sync progress); `run` also calls the model. The team shares one key, one model
quota and one submission rate limit, so only the operator's machine runs them.

```bash
uv run python -m hacker run                    # all tasks, search + automatic submission
uv run python -m hacker run --groups 3,8       # some tasks only
uv run python -m hacker run --no-submit        # search only, candidates in work/candidates/
uv run python -m hacker stress --groups 9      # parallel stress with saved generators, no model calls
uv run python -m hacker verify                 # re-judge saved candidates before submitting
uv run python -m hacker submit                 # submit pending candidates once
uv run python -m hacker watch                  # keep submitting new candidates (one machine only)
uv run python -m hacker status                 # 10x5 grid of hacked solutions
uv run python -m hacker tlcal                  # judge vs local speed per language, from TL verdicts
```

Environment overrides: `HACK_SERVER`, `LLM_BASE`, `LLM_MODEL`, `LLM_PARALLEL`, `CXX`, `HACK_PYTHON`,
`HACK_WORK` (run directory instead of `work/`), `HACK_AGENT=1` (enable the agent strategy),
`HACK_ONLY=tle_sweep,tle` (run only these strategies),
`HACK_BOUNDS=0` (no statement bounds in the validator prompt, for before/after runs).

## Analysis (no model, no server)

```bash
uv run python -m hacker report                 # per-strategy tables (hacks, tokens, time) from the log
uv run python -m hacker passport               # provenance of every confirmed hack -> docs/HACKS.md
uv run python -m hacker bench --work DIR       # score a --no-submit run on tests/bench
```

`report` reads `work/log.jsonl` and `work/state.json` by default; `--log`, `--state` and `--out FILE`
override them (for example a log unpacked from a shared archive). Without a state file the confirmed
hacks come from `CONFIRMED` events. Try it without any run:
`uv run python -m hacker report --log tests/sample_log.jsonl`. The online-stage report is
`docs/REPORT.md`; the log format is `docs/LOG_FORMAT.md`.

`bench` judges every candidate of a run with the reference validator, checker and author solution
of each benchmark problem, not with the system's own artifacts (see `tests/bench/README.md`).
`--compare OTHER_DIR` prints the change between two runs, before and after a harness change:

```bash
HACK_WORK=work-bench uv run python -m hacker run --tasks tests/bench --no-submit   # operator: uses the model
uv run python -m hacker bench --work work-bench
```

## How it works (details)

For every problem Qwen writes three kinds of artifacts, each checked before use; a failing check
goes back to Qwen as feedback (repair loop):

| Artifact | Self-check |
|----------|------------|
| input validator (two, written independently) | must accept every sample; inputs the two disagree on are settled by the author solution, then by a Qwen arbiter that must quote an explicit constraint; an input on which the author solution crashes or hangs is invalid |
| output checker (only if answers are not unique), `checker IN OUT ANS` | must accept the author's output and the sample answers, reject an empty output and reject at least 75% of mutated author outputs (`hacker/probes.py`) |
| random generators (`small` / `edge` / `medium` modes) | at least 5 of 10 outputs must pass the validator |

Then, for every wrong solution not hacked yet, strategies run in rounds from cheap to expensive,
with rising temperature:

1. **cross**: inputs already found for sibling solutions of the same problem (no model calls).
2. **stress**: random tests from the generators, compared with the author's solution (no model calls).
3. **analyze**: Qwen reads the wrong code, explains the bug and proposes concrete inputs.
4. **targeted**: Qwen writes a generator biased toward the suspected bug, then stress.
5. **tle**: Qwen writes a worst-case input generator for this specific code; we time it.
6. **tle_sweep** (`HACK_ONLY`): Qwen writes a generator parameterised by (count, size); the harness
   times a grid of points and keeps the slowest valid input.
7. **agent** (`HACK_AGENT=1`): a tool-calling loop (try_input, try_generator, profile, stress);
   off by default because it dominates the hourly input quota.
8. **slowest**: fallback; the slowest valid input seen so far (the judge is slower than a laptop).

A candidate counts only if the validator accepts it and the wrong solution fails against the
author's solution (or the checker); slow runs are re-timed alone. The submitter packs one
`<id>.in` per solution into a ZIP, uploads it, waits for the verdict and feeds rejections back to
the search.

Every step is logged to `work/log.jsonl` (format: `docs/LOG_FORMAT.md`) for analysis.
