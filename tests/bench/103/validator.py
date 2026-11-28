import sys

def fail(msg):
    sys.stderr.write(msg + "\n")
    sys.exit(1)

lines = sys.stdin.read().split("\n")
if lines and lines[-1] == "":
    lines.pop()
try:
    n, m = [int(x) for x in lines[0].split(" ")]
except (ValueError, IndexError):
    fail("bad first line")
if not 2 <= n <= 2 * 10**5 or not n - 1 <= m <= 2 * 10**5:
    fail("n or m out of range")
if len(lines) != m + 1:
    fail("expected m edge lines")
parent = list(range(n + 1))

def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x

for line in lines[1:]:
    try:
        u, v, w = [int(x) for x in line.split(" ")]
    except ValueError:
        fail("bad edge line")
    if not (1 <= u <= n and 1 <= v <= n) or u == v:
        fail("bad endpoints")
    if not 1 <= w <= 10**9:
        fail("w out of range")
    parent[find(u)] = find(v)
root = find(1)
if any(find(i) != root for i in range(2, n + 1)):
    fail("graph is not connected")
