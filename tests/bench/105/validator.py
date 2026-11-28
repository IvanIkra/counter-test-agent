import sys

def fail(msg):
    sys.stderr.write(msg + "\n")
    sys.exit(1)

lines = sys.stdin.read().split("\n")
if lines and lines[-1] == "":
    lines.pop()
try:
    n, q = [int(x) for x in lines[0].split(" ")]
    a = [int(x) for x in lines[1].split(" ")]
except (ValueError, IndexError):
    fail("bad header or array")
if not (1 <= n <= 3 * 10**5 and 1 <= q <= 3 * 10**5):
    fail("n or q out of range")
if len(a) != n or any(not -10**9 <= x <= 10**9 for x in a):
    fail("bad array")
if len(lines) != q + 2:
    fail("expected q query lines")
for line in lines[2:]:
    try:
        l, r = [int(x) for x in line.split(" ")]
    except ValueError:
        fail("bad query line")
    if not 1 <= l <= r <= n:
        fail("bad query range")
