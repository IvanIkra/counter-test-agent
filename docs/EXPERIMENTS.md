# Experiments log

One entry per change: hypothesis -> change -> result (hacks before/after, time).

| Time | Hypothesis | Change | Result |
|------|------------|--------|--------|
| Sat 13:48 | Random stress vs author solution catches most WA bugs | Baseline pipeline (validator, generators, stress, analyze, targeted, tle) | Task 2: 4/5 in about 1 min, all confirmed by the judge. 2-5 survived (TLE only, local machine faster than judge) |
| Sat 13:55 | The judge is slower than the laptop, so near-limit inputs still TLE | Keep the slowest valid input and submit it as a fallback | After TL of task 2 was lowered to 1.5 s, 2-5 is found as TL directly |
| Sat 13:58 | Qwen misjudges answer uniqueness (said UNIQUE for "any table") | Regex on "выведите любую/any" + author-vs-sample mismatch forces a checker; checker must accept the author output | Task 7: 5 false WA removed; 7-2, 7-4 found with checker. Task 3: checker failed self-check 3x, only TL/RE trusted there |
| Sat 14:00 | Timing under 50 parallel processes is noisy | Re-time slow inputs alone under a global lock | 9-3 "TL 3.48 s" dropped (fits alone) |
| Sat 14:10 | Generators for "valid answer exists" inputs are mostly invalid (2/10 for task 7) | Prompt: build input constructively; accept generators with >= 2/10 valid | pending |
| Sat 14:35 | Generators print extra lines (task 7 printed the answer too) | Feedback repair loop: validator message goes back to Qwen; same for checker self-check failures | pending (quota ran out mid-run) |
| Sat 14:40 | A tool-using agent finds bugs the fixed pipeline misses | `hacker/agent.py`: Qwen calls try_input / try_generator / stress in a loop with real observations | pending |
| Sat 14:42 | — | Model token quota ran out (`insufficient_quota`) after ~0.4M prompt + 0.5M completion tokens, 305 calls | Reuse saved artifacts between runs; token usage shown in `status` |
| Sat 14:55 | Quota shape (from the cabinet) | Stage quota 5M input + 5M output tokens; rolling hourly window ~500k input + ~500k output. First hour used ~490k output, so output/hour is the bottleneck | Plan: code-only answers, lower max_tokens, reuse artifacts, budget per hour |
| Sat 15:17 | Most output tokens are reasoning we discard (tle avg 3326 tokens, code is 10-300) | Prompts: at most 5 lines of analysis then code; max_tokens 2000 (agent step 1500) | Avg output per call: tle 3326 -> 1392 (-58%), targeted 2365 -> 1475 (-38%), agent step 814 -> 468. Small sample (5-12 calls each); hit rate still to be checked |
| Sat 15:20 | Feedback repair fixes broken artifacts | Generator/checker repair loop (see 14:35) | Task 7: generator fixed, 7-1/7-3/7-5 hacked by plain stress; task 3: checker passed self-check on the 2nd attempt. 44/50 confirmed |
| Sat 15:45 | Wrong solutions of one task share bugs | `cross` strategy: try inputs found for sibling solutions first (zero model tokens) | Found an input crashing 9-3 locally, but the judge said NOT_HACKED: see next row |
| Sat 15:46 | Local Python differs from the judge | Python 3.11+ limits int<->str to 4300 digits; the judge does not. Run solutions with PYTHONINTMAXSTRDIGITS=0 | Removes false RE verdicts on big-number tasks |
| Sat 15:46 | Validators add story-implied constraints (task 1: "N2 <= M") and hide exactly the contradictory inputs the statement defines an answer for | Validator/generator prompts: only explicit constraints; generate contradictory inputs when the statement defines their output | Task 1 validator rebuilt without the implied check; 1-5 hacked 20 min later (targeted generator), 45/50 |
| Sat 16:20 | Checkers for "any optimal answer" problems fail because Qwen must re-solve the problem to know the optimum | testlib-style checker: `checker.py INPUT OUTPUT ANSWER`, the optimum is read from the author's answer | Task 3 checker passed self-check on the 1st attempt (0 of 9 before). With `cross`, 3-3 and 3-5 hacked within a minute, 3-4 by stress 2 min later: 48/50 |
| Sat 16:17 | — | Validator prompt over-corrected and dropped "the graph is connected"; judge returned INVALID_TEST for 8-5 | Guarantees ("it is guaranteed that ...") are now mandatory checks |
