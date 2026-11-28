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
    n, s = [int(x) for x in lines[0].split(" ")]
    a = [int(x) for x in lines[1].split(" ")]
except ValueError:
    fail("bad integer")
if not 2 <= n <= 2 * 10**5 or not -2 * 10**9 <= s <= 2 * 10**9:
    fail("n or s out of range")
if len(a) != n or any(not -10**9 <= x <= 10**9 for x in a):
    fail("bad array")
