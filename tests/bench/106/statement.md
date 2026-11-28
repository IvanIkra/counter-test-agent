# 106. Seating cycles

Time limit: 1 second.

There are $n$ guests; guest $i$ moves to chair $p_i$, and $p$ is a permutation of $1, \ldots, n$.
A cycle is a group of guests that only swap chairs among themselves: starting from guest $i$ and
repeatedly moving to $p_i$ we return to $i$. A guest with $p_i = i$ forms a cycle of length one.
Count the cycles.

## Input

The first line contains $n$ ($1 \le n \le 10^5$).
The second line contains a permutation $p_1, \ldots, p_n$ of the numbers $1, \ldots, n$.

## Output

Print the number of cycles.

### Example 1

**Input**

```
4
2 1 4 3
```

**Output**

```
2
```

### Example 2

**Input**

```
3
2 3 1
```

**Output**

```
1
```
