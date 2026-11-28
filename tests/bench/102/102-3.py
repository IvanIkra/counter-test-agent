a, p, b, q = map(int, input().split())
inv = pow(a, -1, b)
x = p + a * ((q - p) * inv % b)
if x == 0:
    x = a * b
print(x)
