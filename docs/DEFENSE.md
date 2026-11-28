# Defense: outline and speaker notes (5-7 min)

Grading: 50% metric on closed problems, 20% architecture, 20% hack ideas, experiments and error
analysis, 10% talk. Time per slide is a target; total 6:30 leaves 30 s of slack.

**Number sources.** Every number below is tagged: [E] = `docs/EXPERIMENTS.md`, [R] = report
(`python3 -m hacker report`), [P] = hack passport `docs/HACKS.md`. Before the talk, rerun the report
on the operator's real log (`work-share.zip`, #5) and the final-day rehearsal (#3); replace every
[P] number with the [R] one and check that they agree. Numbers marked TODO are not available yet.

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

Table from the report (`## Hacks per strategy` + `## Model cost per strategy`). Online stage [P]:

| Strategy | Hacks | Model cost |
|---|---|---|
| `stress` (random generators vs author) | 37 | 0 tokens per run (generators are shared artifacts) |
| `targeted` (bug-biased generator) | 5 | TODO [R] |
| `tle` (worst-case generator) | 2 | TODO [R] |
| `cross` (inputs found for sibling solutions) | 2 | 0 tokens |
| `analyze` (Qwen reads the code, proposes inputs) | 2 | TODO [R] |
| `slowest` (fallback) | 1 | 0 tokens |
| `tle_sweep` (parameter grid, timed) | 1 | TODO [R] |

- Message: cheap strategies take most hacks; model-heavy ones are for the last few
  solutions, and that is where the tokens go (per-hack cost column from [R]).
- Total: 50/50 confirmed, 731 model calls, 1,444,701 input + 898,234 output tokens [P].

## 4. Experiments (2:20): hypothesis -> change -> result

Pick five rows of `docs/EXPERIMENTS.md`, one sentence each:

1. **Token quota.** Most output tokens were reasoning we threw away. Code-first answers,
   at most 5 lines of analysis, `max_tokens` 2000: average output per call `tle` 3326 -> 1392
   (-58%), `targeted` 2365 -> 1475 (-38%), agent step 814 -> 468 [E].
2. **Feedback repair.** Broken artifacts get their failure message back. Task 7 generator fixed,
   three more solutions hacked by plain stress; task 3 checker passed on the 2nd attempt;
   44/50 confirmed [E].
3. **testlib-style checker.** For "any optimal answer" problems Qwen had to re-solve the problem.
   Now `checker IN OUT ANS` reads the optimum from the author's answer: task 3 checker passed on the
   1st attempt (0 of 9 before); 3-3, 3-4, 3-5 hacked within minutes, 48/50 [E].
4. **False TL / false RE.** Parallel timing noise: slow inputs are re-timed alone ("TL 3.48 s"
   dropped, it fits alone). Local Python limits int<->str to 4300 digits, the judge does not:
   run with `PYTHONINTMAXSTRDIGITS=0` [E].
5. **tle_sweep.** 9-3 fails only by time. Qwen writes `gen.py COUNT SIZE`, the harness sweeps a
   4x4 grid: the corner with 499,996 one-digit queries runs ~3.1 s vs 0.7 s for the author,
   hacked at 17:38, 50/50 [E].

Error analysis (one line each): validators that add story-implied constraints hide valid tests
(task 1), validators that drop guarantees produce INVALID_TEST (8-5) [E]; bug classes from
`docs/BUGS.md` (#4) - TODO.

## 5. Limits and what is next (0:40)

- TL verdicts are approximate: the local machine is faster than the judge.
- Checker quality bounds WA verdicts on multi-answer problems; without a checker only TL/RE count.
- The tool-using agent costs ~4k input tokens per step, so it is opt-in.
- Final-day rehearsal numbers (#3): TODO - hacks and tokens within the final's time limit.
- Next: TODO after the rehearsal.

## 6. Closing (0:20)

- One line: "Qwen writes the tools, the harness proves the hack."
- Point to the repo: `README.md`, `docs/EXPERIMENTS.md`, `docs/HACKS.md`, report.

---

## Rehearsal log

| Date | Duration | Notes |
|---|---|---|
| TODO | | |
