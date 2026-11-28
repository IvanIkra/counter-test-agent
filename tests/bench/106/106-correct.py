import sys

data = sys.stdin.buffer.read().split()
n = int(data[0])
p = [0] + [int(x) for x in data[1:1 + n]]
seen = [False] * (n + 1)
cycles = 0
for i in range(1, n + 1):
    if not seen[i]:
        cycles += 1
        j = i
        while not seen[j]:
            seen[j] = True
            j = p[j]
print(cycles)
