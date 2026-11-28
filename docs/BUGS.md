# Bug classes and where the system struggles

Error analysis of the online stage (50/50 hacked) for the defense. Sources: `docs/HACKS.md`
(strategy and tokens per hack), `python3 -m hacker report`, `docs/EXPERIMENTS.md`, and a manual
comparison of the wrong solutions with the author's. No input data of the contest problems here.

## Summary

- **Easy majority.** 37 of 50 hacks came from plain `stress` (random tests vs the author, zero
  model tokens for the search itself). 29 solutions cost no per-solution tokens at all.
- **Hard tail.** 10 solutions (1-5, 3-2, 3-3, 3-4, 3-5, 7-1, 7-3, 7-5, 8-5, 9-3) took about
  1.53M of the 1.65M per-solution tokens (92%) and most of the wall-clock time.
- **What blocked the hard tail was rarely the bug itself.** In 8 of those 10 cases the
  first obstacle was a broken *harness artifact*: a validator that was too strict or too lax, a
  checker that could not judge "any optimal answer" outputs, generators that could not build valid
  inputs, or a time limit that local timing could not show.
- Verdicts of the confirmed hacks: WA 37, RE 6, TL 7.

## Bug classes

| Class | Examples | Hacked by | Cost | What the system missed first |
|-------|----------|-----------|------|------------------------------|
| Logic error on small or edge inputs | groups 4, 5, 6, 10; 1-1..1-3; 2-1..2-4 | `stress:small/edge/medium` in the first round | 0 tokens per solution | Nothing: random small tests are enough. |
| Crash on boundary values (index, recursion, big numbers) | 5-4, 8-3, 9-1, 9-2, 9-4, 9-5 | `stress`, `targeted` | 0 - 26k tokens | A false local RE on 9-3: local Python limits int-to-str conversion to 4300 digits and the judge does not. Fixed with `PYTHONINTMAXSTRDIGITS=0`. |
| Missing special case that the statement defines (contradictory input with a defined answer) | 1-5 (brute force over a fixed range, no check for an impossible floor) | `targeted` after a validator fix | 250k tokens, 137 min | The validator added a constraint the statement only implies, so exactly the inputs that break the solution were rejected as invalid. Fixed by "only explicit constraints" in the validator prompt. |
| Suboptimal answer where any optimal answer is accepted | 3-3, 3-4, 3-5 | `cross` (an input found for a sibling), `stress` | 120k - 185k tokens each, ~145 min | No working checker: Qwen had to re-solve the problem to know the optimum and failed 9 times. Fixed by a testlib-style checker that reads the author's answer. |
| Wrong output on "print any valid table" problems | 7-1, 7-3, 7-5 (and 7-2, 7-4) | `stress`, `analyze`, `targeted` | 18k - 117k tokens | Qwen judged the answer unique (needed a forced checker), and random generators produced mostly invalid inputs (2 of 10) because a valid answer must exist. Fixed by constructive generators and the feedback repair loop. |
| Asymptotically slow (TL by complexity) | 2-5 (linear gcd), 3-1, 3-2, 8-2, 8-4, 8-5 | `stress:edge`, `tle`, `slowest` | 0 - 206k tokens | 8-5: the validator dropped the "graph is connected" guarantee and the judge answered INVALID_TEST. 2-5: locally it runs 0.74 s against a 1.5 s limit; only the `slowest` fallback hit the slower judge. |
| Constant-factor TL close to the limit | 9-3 (heavy per-query work, fine for few large queries) | `tle_sweep` at the max-count / smallest-value corner | 332k tokens, 220 min, 5 rejected submissions | Worst case is not "largest values" but "most queries"; Qwen's worst-case generators aimed at large values, and noisy local timing produced false TL candidates. Fixed by the empirical (count, size) sweep. |

## Strategy effectiveness

| Strategy | Hacks | Misses | Comment |
|----------|-------|--------|---------|
| `stress` | 37 | 142 | Cheapest and most effective; quality depends on the generators. |
| `targeted` | 5 | 118 | Useful when the bug needs a specific structure. |
| `analyze` | 2 | 139 | Qwen reading the code rarely gives a breaking input directly. |
| `tle` | 2 | 100 | Works for complexity bugs, not for constant-factor ones. |
| `cross` | 2 | 0 | Free; sibling solutions of one problem often share a bug. |
| `tle_sweep` | 1 | 1 | Solved the hardest TL case in one run. |
| `slowest` | 1 | 0 | Long-shot fallback; worked once. |
| `agent` | 0 | 5 | 25% of all tokens (mostly input) for no hacks: made opt-in. |

## Known limits

- **TL near the limit.** Local timing is faster than the judge and noisy under load; a hack that
  depends on a 10-50% margin is a guess. Re-timing alone and the "2x the limit" rule for
  distrusted solutions reduce false candidates but do not remove them.
- **Harness artifacts are the single point of failure.** One wrong constraint in the validator
  hides a whole class of inputs (too strict) or wastes submissions on INVALID_TEST (too lax).
  The system cannot tell an over-strict validator from a correct one by itself.
- **Multi-answer problems** depend on a checker that is only as good as its self-check (accepts
  the author's output, rejects empty output); a lenient checker silently hides WA hacks.
- **Model reasoning is the weakest link for subtle bugs.** `analyze` had 2 hacks in 141 tries;
  most hard cases were solved by better harness tools around the model, not by better prompts
  for finding the bug.
- **Quota.** The agent strategy resends the whole dialogue each step and dominates the hourly
  input quota; on the final it stays off unless the stress-based strategies stall.
