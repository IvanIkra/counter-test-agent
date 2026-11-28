# 105. Range sums

Time limit: 1 second.

You are given an array $a_1, \ldots, a_n$ and $q$ queries. For each query $l, r$ print
$a_l + a_{l+1} + \ldots + a_r$.

## Input

The first line contains $n$ and $q$ ($1 \le n, q \le 3 \cdot 10^5$).
The second line contains $a_1, \ldots, a_n$ ($-10^9 \le a_i \le 10^9$).
Each of the next $q$ lines contains $l$ and $r$ ($1 \le l \le r \le n$).

## Output

For each query print the sum on its own line.

### Example 1

**Input**

```
5 3
1 2 3 4 5
1 5
2 3
4 4
```

**Output**

```
15
5
4
```
