import sys

data = sys.stdin.buffer.read().split()
n, s = int(data[0]), int(data[1])
a = list(map(int, data[2:2 + n]))
seen = {}
ans = "-1"
for j, x in enumerate(a):
    if s - x in seen:
        ans = f"{seen[s - x] + 1} {j + 1}"
        break
    seen.setdefault(x, j)
print(ans)
