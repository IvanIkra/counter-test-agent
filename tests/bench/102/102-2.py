a, p, b, q = map(int, input().split())
ans = -1
for x in range(1, a + b):
    if x % a == p and x % b == q:
        ans = x
        break
print(ans)
