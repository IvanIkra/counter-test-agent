import sys

n = int(input())
p = [0] + list(map(int, input().split()))
seen = [False] * (n + 1)


def walk(j):
    if seen[j]:
        return
    seen[j] = True
    walk(p[j])


cycles = 0
for i in range(1, n + 1):
    if not seen[i]:
        cycles += 1
        walk(i)
print(cycles)
