# 104. Two coins

Time limit: 1 second.

You are given $n$ coins with values $a_1, \ldots, a_n$ and a price $s$. Find two different coins
$i \ne j$ with $a_i + a_j = s$. If there are several such pairs, print any of them. If there is no
such pair, print $-1$.

## Input

The first line contains $n$ and $s$ ($2 \le n \le 2 \cdot 10^5$, $-2 \cdot 10^9 \le s \le 2 \cdot 10^9$).
The second line contains $a_1, \ldots, a_n$ ($-10^9 \le a_i \le 10^9$).

## Output

Print two indices $i$ and $j$ ($1 \le i, j \le n$, $i \ne j$) with $a_i + a_j = s$ in any order,
or $-1$ if there is no such pair.

### Example 1

**Input**

```
4 9
1 2 7 11
```

**Output**

```
2 3
```

### Example 2

**Input**

```
3 0
-5 3 5
```

**Output**

```
1 3
```
