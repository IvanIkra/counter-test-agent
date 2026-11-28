"""Unit tests for hacker/probes.py on made-up statement snippets. uv run python tests/test_probes.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hacker.probes import extract_bounds, mutate_output  # noqa: E402


def eq(got, want):
    assert got == want, f"\n got  {got}\n want {want}"


def test_issue_examples():
    eq(extract_bounds(r"$1 \le N \le 1000$"), {"N": (1, 1000)})
    eq(extract_bounds(r"$1 \le a_i \le 10^9$"), {"a_i": (1, 10**9)})
    eq(extract_bounds(r"$1 \le n \le 2 \cdot 10^5$"), {"n": (1, 2 * 10**5)})
    eq(extract_bounds(r"$-10^{18} \le x \le 10^{18}$"), {"x": (-10**18, 10**18)})
    eq(extract_bounds(r"$1 \le a_i \le N$"), {"a_i": (1, "N")})
    eq(extract_bounds(r"$0 \le x, y \le 100$"), {"x": (0, 100), "y": (0, 100)})


def test_operators_and_unicode():
    eq(extract_bounds(r"$1 \leq k \leq 50$"), {"k": (1, 50)})
    eq(extract_bounds("где 1 ≤ n ≤ 10^5 и 1 ≤ m ≤ 2·10^5."), {"n": (1, 10**5), "m": (1, 2 * 10**5)})
    eq(extract_bounds(r"$10^9 \ge t \ge 1$"), {"t": (1, 10**9)})
    eq(extract_bounds(r"$0 \le p < a$"), {"p": (0, "a-1")})
    eq(extract_bounds(r"$1 < w < 10$"), {"w": (2, 9)})
    eq(extract_bounds(r"$1 \le n \times m \le 10^6$"), {})  # a product is not a variable


def test_lists_and_chains():
    eq(extract_bounds(r"$1 \le a_1, a_2, \ldots, a_n \le 10^9$"), {"a_i": (1, 10**9)})
    eq(extract_bounds(r"$1 \le l \le r \le n$"), {"l": (1, "r"), "r": ("l", "n")})
    eq(extract_bounds(r"$1 \le n \le 10^5, 1 \le k \le n$"), {"n": (1, 10**5), "k": (1, "n")})
    eq(extract_bounds(r"$n - 1 \le m \le 2 \cdot 10^5$"), {"m": ("n-1", 2 * 10**5)})
    eq(extract_bounds(r"$|a_i| \le 10^9$"), {"a_i": (-10**9, 10**9)})
    eq(extract_bounds(r"$1 \le u_i, v_i \le n$, $u_i \ne v_i$"), {"u_i": (1, "n"), "v_i": (1, "n")})
    eq(extract_bounds(r"$1 \le a_{i} \le 10^{9}+7$"), {"a_i": (1, 10**9 + 7)})


def test_statement_paragraphs():
    ru = ("Первая строка содержит целое число $n$ ($1 \\le n \\le 100\\,000$) — количество городов.\n"
          "Во второй строке $n$ чисел $h_i$ ($0 \\leq h_i \\leq 10^9$).\n")
    eq(extract_bounds(ru), {"n": (1, 100000), "h_i": (0, 10**9)})
    en = ("The first line contains two integers $n$ and $q$ ($1 \\le n, q \\le 3 \\cdot 10^5$).\n"
          "It is guaranteed that the answer does not exceed $10^{18}$.\n")
    eq(extract_bounds(en), {"n": (1, 3 * 10**5), "q": (1, 3 * 10**5)})
    eq(extract_bounds("No constraints here. Time limit: 2 seconds."), {})


def test_word_forms():
    eq(extract_bounds("одно натуральное число $K$, не превосходящее 100 – количество"), {"K": (1, 100)})
    eq(extract_bounds("The number $n$ does not exceed $2 \\cdot 10^5$."), {"n": (None, 2 * 10**5)})
    eq(extract_bounds("a positive integer $q$ and $t$ at least 3,"), {"q": (1, None), "t": (3, None)})
    eq(extract_bounds("вводятся $N$ натуральных чисел $m_i$, не превышающих $100$."), {"m_i": (1, 100)})
    eq(extract_bounds("Все числа не превышают $10^6$."), {})  # no variable named: nothing to bind
    eq(extract_bounds(r"$(1 \le N \le 10^6)$"), {"N": (1, 10**6)})


def test_output_section_skipped():
    st = ("## Input\n\n$1 \\le n \\le 10$.\n\n## Output\n\nPrint $i$ ($1 \\le i \\le n$).\n\n"
          "### Example 1\n\n```\n3\n```\n")
    eq(extract_bounds(st), {"n": (1, 10)})


def test_mutations():
    out = "3\n1 2 3\nYES\n"
    m = mutate_output(out, seed=1, n=20)
    assert m == mutate_output(out, seed=1, n=20), "not deterministic"
    assert len(m) == len(set(m)) and 10 <= len(m) <= 20, len(m)
    assert all(x.split() != out.split() for x in m), "a mutation equals the original"
    assert "" in m, "empty output missing"
    assert any(x.split()[-1] == "NO" for x in m if x.split()), "YES/NO flip missing"
    assert mutate_output(out, seed=2) != m
    eq(mutate_output("", n=5), [])
    one = mutate_output("42\n", n=10)
    assert one and all(x.split() != ["42"] for x in one) and ("41\n" in one or "43\n" in one)
    assert mutate_output("0.500000\n", n=5)[0].split() != ["0.500000"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"probes OK: {len(tests)} checks")
