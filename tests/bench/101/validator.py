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
    a = [int(x) for x in lines[1].split(" ")]
except ValueError:
    fail("bad integer")
if not 2 <= n <= 2 * 10**5:
    fail("n out of range")
if len(a) != n:
    fail("expected n numbers")
if any(not -10**9 <= x <= 10**9 for x in a):
    fail("a_i out of range")
