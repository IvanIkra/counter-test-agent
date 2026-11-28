# hacker: an LLM agent that finds counter-tests for wrong solutions

Given a problem statement, the author's correct solution and several wrong solutions, the
system finds valid inputs on which each wrong solution gives a wrong answer, crashes or
exceeds the time limit, and submits them to the contest server.

Built for the Hack Contest of the HSE Faculty of Computer Science and Avito (November 2026), a team
competition in building AI agents that hack wrong solutions, like hacks on Codeforces.

All LLM calls go to the contest-provided `Qwen/Qwen3-Coder-Next` (OpenAI-compatible API).

## Requirements

- Python 3.11+ (standard library only, no packages to install). Recommended: [uv](https://docs.astral.sh/uv/),
  which uses the pinned version from `.python-version` (3.14) for the system **and** for the Python
  solutions it runs, so local timings match between machines: prefix every command with `uv run`,
  e.g. `uv run python -m hacker run --no-submit`. Without uv, plain `python3 -m hacker ...` works too.
  Some solutions call `sys.set_int_max_str_digits`, which older versions lack: the macOS system
  `python3` (3.9) fails on them. Point `HACK_PYTHON` at a newer interpreter if `python3` is older.
- A C++17 compiler (`g++` or `clang++`; a `<bits/stdc++.h>` shim is included for clang)

## Setup

```bash
mkdir -p .secrets && printf '%s' "<team key>" > .secrets/participant.token
python3 -m hacker fetch              # problem list and limits -> work/problems.json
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
python3 -m py_compile hacker/*.py
python3 -m hacker --help
python3 tests/check_tasks.py                              # compile all solutions in tasks/, run them on the samples
python3 tests/check_tasks.py --tasks tests/fixtures/problems # same on a made-up problem, without the archive
```

`check_tasks.py` prints one line per solution with the result on each sample (`ok`, `diff`, `RE`,
`TL`, or a compile error) and fails if a solution does not build or crashes, or if the author's
solution disagrees with a sample on a problem with a unique answer. Wrong solutions may show `diff`.

## Run

`fetch`, `run`, `submit`, `watch` and `status` need the team key and call the contest server;
`status` also calls it to sync progress.

```bash
python3 -m hacker run                    # all tasks, search + automatic submission
python3 -m hacker run --groups 3,8       # some tasks only
python3 -m hacker run --no-submit        # search only, candidates in work/candidates/
python3 -m hacker submit                 # submit pending candidates once
python3 -m hacker watch                  # keep submitting new candidates (one machine only)
python3 -m hacker status                 # 10x5 grid of hacked solutions
python3 -m hacker passport               # provenance of every confirmed hack -> docs/HACKS.md
python3 -m hacker report                 # per-strategy tables (hacks, tokens, time) from the log
```

`report` reads `work/log.jsonl` and `work/state.json` by default; `--log`, `--state` and `--out FILE`
override them (for example a log unpacked from a shared archive). Without a state file the confirmed
hacks come from `CONFIRMED` events. Try it without any run: `python3 -m hacker report --log tests/sample_log.jsonl`.

Environment overrides: `HACK_SERVER`, `LLM_BASE`, `LLM_MODEL`, `LLM_PARALLEL`, `CXX`, `HACK_PYTHON`.

## How it works

For every problem Qwen writes three artifacts, each checked before use:

| Artifact | Self-check |
|----------|------------|
| input validator | must accept every sample from the statement |
| output checker (only if answers are not unique) | must accept the author's output and the sample answers |
| random generators (`small` / `edge` / `medium` modes) | at least 5 of 10 outputs must pass the validator |

Then, for every wrong solution not hacked yet, strategies run in rounds with rising temperature:

1. **stress**: random tests from the generators, compared with the author's solution.
2. **analyze**: Qwen reads the wrong code, explains the bug and proposes concrete inputs.
3. **targeted**: Qwen writes a generator biased toward the suspected bug, then stress.
4. **tle**: Qwen writes a worst-case input generator for this specific code; we time it.
5. **slowest**: fallback; the slowest valid input seen so far (the judge is slower than a laptop).

A candidate counts only if the validator accepts it and the wrong solution fails against the
author's solution (or the checker). The submitter packs one `<id>.in` per solution into a ZIP,
uploads it, waits for the verdict and feeds rejections back to the search.

Every step is logged to `work/log.jsonl` for analysis.
