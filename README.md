# hacker: an LLM agent that finds counter-tests for wrong solutions

Given a problem statement, the author's correct solution and several wrong solutions, the
system finds valid inputs on which each wrong solution gives a wrong answer, crashes or
exceeds the time limit, and submits them to the contest server.

All LLM calls go to the contest-provided `Qwen/Qwen3-Coder-Next` (OpenAI-compatible API).

## Requirements

- Python 3.10+ (standard library only, no packages to install)
- A C++17 compiler (`g++` or `clang++`; a `<bits/stdc++.h>` shim is included for clang)

## Setup

```bash
mkdir -p .secrets && printf '%s' "<team key>" > .secrets/participant.token
python3 -m hacker fetch              # problem list and limits -> work/problems.json
```

Put the problem archive into `tasks/`:

```
tasks/<g>/statement.md
tasks/<g>/<g>-correct.(py|cpp)
tasks/<g>/<g>-<k>.(py|cpp)
```

## Run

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
