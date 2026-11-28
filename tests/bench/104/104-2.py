import sys

data = sys.stdin.buffer.read().split()
n, s = int(data[0]), int(data[1])
a = list(map(int, data[2:2 + n]))
pos = {x: i for i, x in enumerate(a)}
ans = "-1"
for i, x in enumerate(a):
    if s - x in pos:
        ans = f"{i + 1} {pos[s - x] + 1}"
        break
print(ans)
