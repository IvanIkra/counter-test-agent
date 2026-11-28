# 103. Toll roads

Time limit: 2 seconds.

A country has $n$ cities and $m$ two-way roads; road $i$ connects cities $u_i$ and $v_i$ and costs
$w_i$ to use. It is guaranteed that every city can be reached from every other city. Find the
cheapest cost of a route from city $1$ to city $n$.

## Input

The first line contains $n$ and $m$ ($2 \le n \le 2 \cdot 10^5$, $n - 1 \le m \le 2 \cdot 10^5$).
Each of the next $m$ lines contains $u_i$, $v_i$, $w_i$ ($1 \le u_i, v_i \le n$, $u_i \ne v_i$,
$1 \le w_i \le 10^9$). Several roads may connect the same pair of cities.
It is guaranteed that the road network is connected.

## Output

Print the minimum total cost of a route from city $1$ to city $n$.

### Example 1

**Input**

```
3 2
1 2 4
2 3 5
```

**Output**

```
9
```

### Example 2

**Input**

```
4 4
1 2 1
2 4 1
1 3 1
3 4 5
```

**Output**

```
2
```
