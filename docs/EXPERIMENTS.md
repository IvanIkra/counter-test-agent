# Experiments log

One entry per change: hypothesis -> change -> result (hacks before/after, time).

| Time | Hypothesis | Change | Result |
|------|------------|--------|--------|
| Sat 13:48 | Random stress vs author solution catches most WA bugs | Baseline pipeline (validator, generators, stress, analyze, targeted, tle) | Task 2: 4/5 in about 1 min, all confirmed by the judge. 2-5 survived (TLE only, local machine faster than judge) |
| Sat 13:55 | The judge is slower than the laptop, so near-limit inputs still TLE | Keep the slowest valid input and submit it as a fallback | pending |
