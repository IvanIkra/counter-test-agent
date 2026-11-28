import sys

def fail(msg):
    sys.stderr.write(msg + "\n")
    sys.exit(1)

text = sys.stdin.read()
lines = text.split("\n")
if lines and lines[-1] == "":
    lines.pop()
if len(lines) != 1:
    fail("expected exactly 1 line")
try:
    a, p, b, q = [int(x) for x in lines[0].split(" ")]
except ValueError:
    fail("expected four integers")
if not (1 <= a <= 10**5 and 1 <= b <= 10**5):
    fail("a or b out of range")
if not (0 <= p < a and 0 <= q < b):
    fail("p or q out of range")
