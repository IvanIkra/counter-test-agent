import sys
from collections import deque

data = sys.stdin.buffer.read().split()
n, m = int(data[0]), int(data[1])
g = [[] for _ in range(n + 1)]
for i in range(m):
    u, v, w = int(data[2 + 3 * i]), int(data[3 + 3 * i]), int(data[4 + 3 * i])
    g[u].append((v, w))
    g[v].append((u, w))
cost = [-1] * (n + 1)
cost[1] = 0
dq = deque([1])
while dq:
    u = dq.popleft()
    for v, w in g[u]:
        if cost[v] == -1:
            cost[v] = cost[u] + w
            dq.append(v)
print(cost[n])
