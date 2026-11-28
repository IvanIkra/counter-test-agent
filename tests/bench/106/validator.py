import sys

def fail(msg):
    sys.stderr.write(msg + "\n")
    sys.exit(1)

lines = sys.stdin.read().split("\n")
if lines and lines[-1] == "":
    lines.pop()
if len(lines) != 2:
    fail("expected exactly 2 lines")
try:
    n = int(lines[0])
    p = [int(x) for x in lines[1].split(" ")]
except ValueError:
    fail("bad integer")
if not 1 <= n <= 10**5:
    fail("n out of range")
if sorted(p) != list(range(1, n + 1)):
    fail("not a permutation of 1..n")
