import sys

parts = sys.stdin.read().split()
ok = len(parts) == 2 and all(p.isdigit() and 0 <= int(p) <= 10 for p in parts)
sys.exit(0 if ok else 1)
