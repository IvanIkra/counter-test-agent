# Held-out benchmark

Made-up problems the system has never seen, for measuring harness changes before the final
(the 10 online problems are already 50/50, so tuning on them overfits). Same layout as the
contest archive, so `uv run python -m hacker run --tasks tests/bench --no-submit` works; group ids start
at 101 to avoid clashes with contest ids.

```
<g>/statement.md          English statement, "Time limit: N seconds", LaTeX constraints
<g>/<g>-correct.(py|cpp)  author solution
<g>/<g>-<k>.(py|cpp)      wrong solutions
<g>/validator.py          reference validator (stdin = input, exit 0 = valid); never shown to the system
<g>/checker.py            multi-answer problems only: checker.py INPUT OUTPUT ANSWER, exit 0 = accepted
<g>/meta.json             time limit and, per wrong solution, bug class, expected verdict, note
```

Score a run (no model calls; the run itself is the operator's, it uses the model):

```bash
HACK_WORK=work-bench uv run python -m hacker run --tasks tests/bench --no-submit   # operator
uv run python -m hacker bench --work work-bench                                  # score
uv run python -m hacker bench --work work-after --compare work-before            # before/after a change
```

Each candidate is judged by the problem's own `validator.py`, `checker.py` and author solution,
not by the system's artifacts: `hacked`, `invalid` (the system's validator was too lax),
`no_fail` (valid, but the wrong solution passes) or `missed`.

**No counter-tests live here.** Only the pipeline produces inputs; the samples in the statements
pass every wrong solution (`tests/check_tasks.py --tasks tests/bench` fails otherwise).

6 problems, 19 wrong solutions:

| Problem | Topic | Wrong solutions (class, expected verdict) |
|---|---|---|
| 101 | max product of a pair | overflow (WA); small-case logic x2 (WA); complexity TL |
| 102 | two congruences, `-1` if impossible | contradictory input with a defined answer (TL); small-case logic (WA); crash (RE) |
| 103 | cheapest route, graph guaranteed connected | overflow (WA); small-case logic (WA); complexity TL on adversarial graphs* |
| 104 | pair with a given sum, any pair, `-1` if none (reference checker) | multi-answer wrong indices (WA); small-case logic (WA); complexity TL |
| 105 | range sums, up to 3e5 queries | constant-factor TL* (uncalibrated); complexity TL; overflow (WA) |
| 106 | cycles of a permutation | crash only at the maximum n* (RE); recursion depth (RE); small-case logic (WA) |

\* marked `hard_for_random` in `meta.json`: plain random small tests are unlikely to break it.

Checks done when the problems were written (author solution only, no wrong solution was run on
a generated input): each author agrees with a brute force on 300 random small inputs, and runs in
at most 0.05 s on a max-size input on a laptop. The constant-factor TL of 105-1 is not calibrated;
the baseline benchmark run shows whether it is reachable.
