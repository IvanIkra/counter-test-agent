"""All prompts sent to Qwen. Edit here to run prompt experiments (log the change in docs/EXPERIMENTS.md)."""

SYSTEM = (
    "You are an expert competitive programmer and a careful tester. "
    "You write correct, simple, self-contained code. Answer concisely."
)

REFERENCE = """Write a CORRECT Python 3 solution for the problem below.
Correctness matters far more than speed: prefer the most straightforward / brute-force approach
that is obviously correct on small inputs (the inputs we test with are small).
Handle every special case described in the statement exactly (output format, edge cases, ties).
Read from stdin, write to stdout. Use Python integers (no overflow).
Return only one ```python code block, no explanation.

PROBLEM STATEMENT:
{statement}
"""

VALIDATOR = """Write a Python 3 input validator for the problem below.
It reads the whole test from stdin and must exit with code 0 if the input satisfies EVERY constraint
and format rule in the statement, and exit with code 1 (after printing the reason to stderr) otherwise.
Check: number of lines and tokens, integer formats, all value ranges, sizes, and any structural
guarantees stated (distinctness, connectivity, sortedness, sum limits, etc.).
Check every constraint that is EXPLICITLY written in the statement, INCLUDING every guarantee
("it is guaranteed that ...", "Гарантируется, что ..."): connectivity, distinctness, existence of an
answer, sortedness, etc. These guarantees are mandatory checks. Also check any limit on the total
input size (bytes / megabytes / total length) if the statement gives one.
Do NOT add constraints that only seem implied by the story (e.g. "a floor number cannot exceed the
number of floors", "the data must be consistent"): if the statement says what to print for
contradictory, impossible or ambiguous data, such inputs ARE valid and must be accepted.
Allow a trailing newline / trailing spaces.
Return only one ```python code block, no explanation.

PROBLEM STATEMENT:
{statement}
{bounds}"""

GENERATOR = """Write a Python 3 random test generator for the problem below.
Usage: python gen.py SEED MODE
- SEED: integer, seed random with it.
- MODE: "small" -> tiny inputs (sizes and values mostly 1..10, sometimes up to 30) so brute force is fast;
         "edge"  -> inputs built around boundaries: minimal values, maximal values from the constraints,
                    equal elements, zeros/ones, degenerate structures, values near 2^31 / 2^63 if allowed;
         "medium"-> moderate sizes (up to ~200 elements) with random values over the full allowed range.
Every generated input MUST satisfy all EXPLICIT constraints of the statement exactly. Do not
add story-implied restrictions; if the statement defines an output for contradictory/impossible
data, generate such inputs often too. If the statement
guarantees a property that random data rarely has (e.g. "a valid answer exists", a tree, a valid
tournament table), build the input constructively: generate a random underlying object first,
then derive the input from it.
Print ONLY the test input to stdout (never the answer or any comments).
Return only one ```python code block, no explanation.

PROBLEM STATEMENT:
{statement}
"""

CHECKER = """Decide whether the problem below has a UNIQUE correct output for every input
(ignoring whitespace and letter case of words like YES/NO).
If it is unique, reply with the single word UNIQUE and nothing else.
Otherwise (the statement allows "any" of several answers, or real-number answers with tolerance)
write a Python 3 checker: usage `python checker.py INPUT_FILE OUTPUT_FILE ANSWER_FILE`.
ANSWER_FILE is the jury's correct output for this input. Exit 0 if OUTPUT_FILE is a correct answer,
1 otherwise. Verify the contestant's answer against the input (simulate / check the construction),
and take optimal values (minimum cost, maximum count, ...) from ANSWER_FILE instead of computing
them yourself: the contestant's answer must be valid and exactly as good as the jury's.
Be robust to malformed output (wrong token count, non-numbers -> exit 1).
Return one ```python code block, no explanation.

PROBLEM STATEMENT:
{statement}
"""

CHECKER_FORCED = """The problem below allows SEVERAL correct outputs (or real-number answers with tolerance).
Write a Python 3 checker: usage `python checker.py INPUT_FILE OUTPUT_FILE ANSWER_FILE`.
ANSWER_FILE is the jury's correct output for this input. Exit 0 if OUTPUT_FILE is a correct answer,
1 otherwise. Verify the contestant's answer against the input (simulate / check the construction),
and take optimal values (minimum cost, maximum count, ...) from ANSWER_FILE instead of computing
them yourself: the contestant's answer must be valid and exactly as good as the jury's.
Be robust to malformed output (wrong token count, non-numbers, empty output -> exit 1).
Return one ```python code block, no explanation.

PROBLEM STATEMENT:
{statement}
"""

ANALYZE = """Below is a problem and a WRONG solution ({language}) that fails on some valid input.
Find the bug. Think about: off-by-one, boundaries (min/max values), overflow of 32/64-bit ints,
special cases from the statement, wrong formula, wrong output format, uninitialized values,
precision, and too-slow complexity (time limit {tl} s).

First explain the bug(s) in at most 5 short lines.
Then give up to {n} DIFFERENT concrete inputs that make this solution give a wrong answer, crash or
exceed the time limit. Each input must satisfy all constraints of the statement.
Wrap EACH input exactly like this:
<test>
...input...
</test>
Keep inputs short unless the bug needs a large input; if a large input is needed, instead write a
Python generator for it in a ```python block that prints the input.

PROBLEM STATEMENT:
{statement}

WRONG SOLUTION:
```
{source}
```
"""

TARGETED_GEN = """Below is a problem and a WRONG solution ({language}).
Write a Python 3 random test generator that is biased towards inputs that trigger the bug in THIS
solution (based on your analysis of the code), while still covering random cases.
Usage: python gen.py SEED  (seed random with SEED). Keep inputs small (brute force must check them
quickly) unless the bug needs big numbers. Every input MUST satisfy all constraints.
Answer format: START your answer with ONE ```python code block (put your reasoning in short code comments), then at most 2 lines of text.

PROBLEM STATEMENT:
{statement}

WRONG SOLUTION:
```
{source}
```
"""

TLE_GEN = """Below is a problem and a solution ({language}) that may be too slow (time limit {tl} s).
The judge is about 1.5-2x faster than a typical laptop, so the input must make this solution run far
beyond the limit: count the total work for the maximal input and push every cost the code has
(precomputation, per-query cost, big-number arithmetic, parsing) to the maximum the constraints allow.
When the input size is limited (bytes or total length), compare BOTH extremes: a few huge values vs
the maximum possible NUMBER of tiny queries/elements (e.g. one-character lines). Per-item overhead
(I/O, parsing, hashing, lookups) often dominates in the many-small-items case.
Analyse its worst-case complexity and write a Python 3 program that prints ONE maximal valid input
designed to make THIS solution as slow as possible (or blow up recursion depth / memory).
Respect every constraint of the statement exactly (maximal sizes and values are allowed).
Respect any limit on the total input size (bytes/megabytes) exactly. The generator must finish in a few seconds.
Answer format: START your answer with ONE ```python code block (put your reasoning in short code comments), then at most 2 lines of text.

PROBLEM STATEMENT:
{statement}

SOLUTION:
```
{source}
```
"""

REPAIR = """You wrote a Python 3 {what} for the problem below, but it fails a self-check.

FAILURE:
{feedback}

YOUR CODE:
```python
{code}
```

Fix the code. Keep the same usage. Return only one ```python code block, no explanation.

PROBLEM STATEMENT:
{statement}
"""

AGENT = """You are hacking a WRONG solution ({language}, time limit {tl} s) of the problem below.
Goal: find a VALID input on which it gives a wrong answer, crashes, or exceeds the time limit.
You have tools that really run the wrong solution and the author's correct solution, and validate inputs.

Work in a loop:
1. Read the code and state ONE concrete hypothesis about the bug (one or two sentences).
2. Test it with a tool (try_input for small hand-made cases, stress with a generator biased
   to the hypothesis, try_generator for one large worst-case input).
3. Read the observation. If the input was invalid, fix it. If both outputs agree, refine or
   switch hypothesis. Look for: boundaries, overflow, special cases from the statement,
   output format, precision, worst-case complexity, deep recursion.
For time-limit attacks: the judge machine is about 1.5-2x FASTER than ours, so an input only counts
if the wrong solution runs more than 2.5x the time limit here. Use `profile` to see where the time
goes, then grow exactly that cost (input size, number of queries, worst-case values) to the maximum
the constraints allow. Under an input-size limit try both a few huge values and the maximum
NUMBER of tiny queries/elements; per-item overhead often dominates.
Always call a tool; keep your own text to one or two sentences per step. Inputs must satisfy every constraint.

PROBLEM STATEMENT:
{statement}

WRONG SOLUTION:
```
{source}
```
"""

TLE_PARAM = """Write a Python 3 test generator for the problem below with usage:
    python gen.py COUNT_FRACTION SIZE_FRACTION
Both arguments are floats in [0, 1].
- COUNT_FRACTION scales the NUMBER of elements / queries / lines: 1.0 = the maximum the constraints allow.
- SIZE_FRACTION scales the MAGNITUDE / LENGTH of each value: 1.0 = maximal values / longest numbers or strings.
If the statement limits the total input size (bytes / total length), the output must ALWAYS respect it:
when both fractions are high, reduce the count so the input fits.
Corner (1.0, 0.0) is important: the MAXIMUM NUMBER of the SMALLEST valid values (e.g. single-digit
numbers or 1-character strings), as many as the count AND size limits allow (fill the size limit).
The generator must finish in under 5 seconds for every argument pair: build output with
"\n".join(...) / sys.stdout.write, never call str() on huge integers inside loops.
Fill values in a way that is hard for the solution below (e.g. values that hit its slow paths),
but every input must satisfy all constraints. Print ONE test.
START your answer with ONE ```python code block, then at most 2 lines of text.

PROBLEM STATEMENT:
{statement}

SOLUTION TO SLOW DOWN ({language}):
```
{source}
```
"""

BOUNDS_HINT = """
NUMERIC BOUNDS (extracted automatically from the statement; may be incomplete or wrong; where they
differ from the statement, the statement wins; add no bound that is not written in the statement):
{lines}
"""

VALIDATOR_ARBITER = """Two input validators for the problem below disagree on this input.
One of them rejects it with the message shown. Decide whether the input is VALID.

The input is INVALID only if it breaks a constraint or guarantee that is EXPLICITLY written in the
statement (value ranges, sizes, format, "it is guaranteed that ..."). Constraints that only seem
implied by the story do not count: if the statement says what to print for contradictory,
impossible or ambiguous data, such inputs are VALID.

Answer with exactly one line:
INVALID: "<the exact constraint quoted from the statement>" - <how the input breaks it>
or
VALID

REJECTING VALIDATOR SAYS:
{reason}

INPUT ({size} bytes{cut}):
{input}

PROBLEM STATEMENT:
{statement}
"""
