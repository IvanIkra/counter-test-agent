a, p, b, q = map(int, input().split())
x = 1
while True:
    if x % a == p and x % b == q:
        print(x)
        break
    x += 1
