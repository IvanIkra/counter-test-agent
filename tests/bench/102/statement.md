# 102. Two clocks

Time limit: 1 second.

Find the smallest positive integer $x$ such that $x \bmod a = p$ and $x \bmod b = q$.
Such a number does not always exist: in that case print $-1$.

## Input

One line with four integers $a$, $p$, $b$, $q$ ($1 \le a, b \le 10^5$, $0 \le p < a$, $0 \le q < b$).

## Output

Print the smallest positive $x$ with $x \bmod a = p$ and $x \bmod b = q$, or $-1$ if there is no
such $x$.

### Example 1

**Input**

```
5 2 3 1
```

**Output**

```
7
```

### Example 2

**Input**

```
7 3 1 0
```

**Output**

```
3
```
