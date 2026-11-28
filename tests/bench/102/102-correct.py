a, p, b, q = map(int, input().split())
ans = -1
for k in range(b + 1):
    x = p + k * a
    if x > 0 and x % b == q:
        ans = x
        break
print(ans)
