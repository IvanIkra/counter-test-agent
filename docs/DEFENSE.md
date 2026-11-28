# Defense: outline and speaker notes (5-7 min)

Grading: 50% metric on closed problems, 20% architecture, 20% hack ideas, experiments and error
analysis, 10% talk. Time per slide is a target; total 6:30 leaves 30 s of slack.

**Number sources.** Every number below is tagged: [E] = `docs/EXPERIMENTS.md`, [R] = report on the
online-stage log, `docs/REPORT.md` (`uv run python -m hacker report`), [B] = `docs/BUGS.md` (error
analysis, built on the hack passport `docs/HACKS.md`), [T] = `tests/bench/README.md`. The report's
strategy attribution agrees with the passport for all 50 hacks. Token counts differ by definition:
[B] counts per-solution tokens spent **up to each hack** (1.65M), [R] counts all per-solution tokens
of the stage, including work after a hack and on rejected candidates (about 2.04M); say which one is
on the slide. Rerun the report after the final-day rehearsal (#3); numbers marked TODO are not
available yet.

---

## 1. The problem (0:40)

- Input per problem: statement, author's correct solution, 5 wrong solutions.
- Goal: a **valid** input on which a wrong solution gives WA, crashes or exceeds the TL.
  One point per first hack of each wrong solution.
- Constraints that shaped the design: one model (`Qwen/Qwen3-Coder-Next`), ~500k input + ~500k
  output tokens per rolling hour and 5M + 5M per stage [E]; one submission per 30 s.
- No counter-test is written by hand: the final runs only the system on closed problems.

## 2. Architecture (1:10)

Diagram (left to right):

```
statement + solutions
   |
   v
Qwen writes artifacts ──> self-checks ──> repair loop (failure message back to Qwen)
   validator               accepts every sample
   checker (if needed)     accepts author's + sample output, rejects empty output
   generators              >= 5 of 10 outputs pass the validator
   |
   v
per wrong solution, rounds from cheap to expensive:
   cross -> stress -> analyze -> targeted -> tle (-> tle_sweep, agent) -> slowest
   |
   v
judge: valid? wrong fails vs author / checker? TL re-timed alone
   |
   v
submitter (ZIP, verdict polling) ── rejection ──> back to the search
```

- Key idea: Qwen never decides that a test works. The harness runs real code and only accepts
  an input that the validator accepts and on which the wrong solution actually fails.
- Artifacts are cached per problem and reused across runs (saves quota).

## 3. Strategies and their share of hacks (1:00)

From `docs/REPORT.md` [R] (hacks = first confirmed hack per solution; tokens = input + output):

| Strategy | Hacks | Model calls | Tokens per hack |
|---|---|---|---|
| `stress` (random generators vs author) | 37 (74%) | 0 | 0 |
| `targeted` (bug-biased generator) | 5 (10%) | 136 | 96,693 |
| `tle` (worst-case generator) | 2 | 143 | 285,565 |
| `cross` (inputs found for sibling solutions) | 2 | 0 | 0 |
| `analyze` (Qwen reads the code, proposes inputs) | 2 | 142 | 191,178 |
| `slowest` (fallback) | 1 | 0 | 0 |
| `tle_sweep` (parameter grid, timed) | 1 | 9 | 21,825 |
| `agent` (tool-calling loop) | 0 | 144 | - (25% of all tokens) |
| shared artifacts (validator, checker, generators) | - | 157 | 13% of all tokens |

- Message: 39 of 50 hacks (stress + cross) cost no per-solution tokens; the shared generators
  that stress runs on are 13% of the tokens. Model-heavy strategies take the last few solutions.
- The agent used 25% of the tokens and found nothing: that is why it is opt-in [R].
- Median search time per hacked solution 2 s, max 1200 s [R].
- Total: 50/50 confirmed, 731 model calls, 1,444,701 input + 898,234 output tokens,
  232 quota waits [R].

## 4. Experiments (2:20): hypothesis -> change -> result

Pick five rows of `docs/EXPERIMENTS.md`, one sentence each:

1. **Token quota.** Most output tokens were reasoning we threw away. Code-first answers,
   at most 5 lines of analysis, `max_tokens` 2000: average output per call `tle` 3326 -> 1392
   (-58%), `targeted` 2365 -> 1475 (-38%), agent step 814 -> 468 [E].
2. **Feedback repair - an honest result.** Broken artifacts get their failure message back.
   Checkers benefited (task 3 checker passed on the 2nd attempt [E]). For generators the log
   shows 2 repair attempts and 0 passed [R]; task 7 was unblocked by a freshly generated
   generator (10/10 valid), after which 7-1, 7-3, 7-5 fell to plain stress. Lesson: check a
   claim in the log, not in the run output.
3. **testlib-style checker.** For "any optimal answer" problems Qwen had to re-solve the problem.
   Now `checker IN OUT ANS` reads the optimum from the author's answer: task 3 checker passed on the
   1st attempt (0 of 9 before); 3-3, 3-4, 3-5 hacked within minutes, 48/50 [E].
4. **False TL / false RE.** Parallel timing noise: slow inputs are re-timed alone ("TL 3.48 s"
   dropped, it fits alone). Local Python limits int<->str to 4300 digits, the judge does not:
   run with `PYTHONINTMAXSTRDIGITS=0` [E].
5. **tle_sweep.** 9-3 fails only by time. Qwen writes `gen.py COUNT SIZE`, the harness sweeps a
   4x4 grid: the corner with 499,996 one-digit queries runs ~3.1 s vs 0.7 s for the author,
   hacked at 17:38, 50/50 [E].

### Error analysis (inside the 2:20, ~40 s): where the system struggles [B]

- **Easy majority, hard tail.** 29 of 50 solutions cost no per-solution tokens; 10 solutions
  (1-5, 3-2..3-5, 7-1, 7-3, 7-5, 8-5, 9-3) took 92% of the per-solution tokens spent up to the hack.
- **The obstacle was rarely the bug itself.** In 8 of those 10 cases the first blocker was a broken
  harness artifact: an over-strict validator (1-5: an implied constraint hid exactly the breaking
  inputs), a lax one (8-5: dropped "the graph is connected", INVALID_TEST), a checker that could
  not judge "any optimal answer" (group 3), generators that could not build valid inputs (group 7),
  or a time limit local timing could not show (2-5, 9-3).
- One-slide table, bug class -> how it was hacked [B]:

| Bug class | Hacked by | What blocked it first |
|---|---|---|
| Logic error on small / edge inputs | `stress`, first round, 0 tokens | nothing |
| Crash on boundary values | `stress`, `targeted` | false local RE (int-to-str digit limit) |
| Special case the statement defines | `targeted` after a validator fix | over-strict validator |
| Suboptimal answer, any optimum accepted | `cross`, `stress` | no working checker |
| Complexity TL | `stress:edge`, `tle`, `slowest` | lax validator; judge slower than local |
| Constant-factor TL near the limit | `tle_sweep` | worst case is "most queries", not "largest values" |

- Confirmed verdicts: WA 37, RE 6, TL 7 [B].

## 5. Limits and what is next (0:40)

- TL verdicts are approximate: the local machine is faster than the judge.
- Checker quality bounds WA verdicts on multi-answer problems; without a checker only TL/RE count.
- The tool-using agent costs ~4k input tokens per step, so it is opt-in.
- Checker self-check is the weakest artifact: 6 of 27 checker attempts passed [R].
- Final-day rehearsal numbers (#3): TODO - hacks and tokens within the final's time limit.
- **Next, already built: measuring on unseen problems.** The 10 online problems are solved, so
  tuning on them overfits [E]. Held-out benchmark `tests/bench/`: 6 made-up problems, 19 wrong
  solutions covering every bug class above, 3 of them marked hard for random tests [T].
  `uv run python -m hacker bench` scores a run with the reference validators and checkers, so a lax
  system validator shows up as an error, not a hack. Baseline score: TODO (operator's run).
- **Next, built and waiting for that measurement** [E]: validator self-checks (explicit bounds
  from the statement via `hacker/probes.py`, the author solution as an oracle, two independent
  validators), and a checker self-check that must reject at least 75% of mutated author outputs.

## 6. Closing (0:20)

- One line: "Qwen writes the tools, the harness proves the hack."
- Point to the repo: `README.md`, `docs/EXPERIMENTS.md`, `docs/BUGS.md`, `docs/HACKS.md`,
  `docs/REPORT.md`, `tests/bench/`.

---

## Rehearsal log

| Date | Duration | Notes |
|---|---|---|
| TODO | | |
