"""checker.py INPUT OUTPUT ANSWER: exit 0 if OUTPUT is accepted."""
import sys

def verdict(ok, msg=""):
    if not ok:
        sys.stderr.write(msg + "\n")
    sys.exit(0 if ok else 1)

inp = open(sys.argv[1]).read().split()
out = open(sys.argv[2]).read().split()
ans = open(sys.argv[3]).read().split()
n, s = int(inp[0]), int(inp[1])
a = [int(x) for x in inp[2:2 + n]]
if ans == ["-1"]:
    verdict(out == ["-1"], "a pair does not exist, expected -1")
if len(out) != 2:
    verdict(False, "expected two indices")
try:
    i, j = int(out[0]), int(out[1])
except ValueError:
    verdict(False, "indices are not integers")
verdict(1 <= i <= n and 1 <= j <= n and i != j and a[i - 1] + a[j - 1] == s, "not a valid pair")
