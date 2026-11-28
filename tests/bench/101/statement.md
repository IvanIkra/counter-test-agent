# 101. Best pair

Time limit: 1 second.

You are given $n$ integers $a_1, a_2, \ldots, a_n$. Choose two different positions $i \ne j$ and
maximise the product $a_i \cdot a_j$. Print the maximum product.

## Input

The first line contains one integer $n$ ($2 \le n \le 2 \cdot 10^5$).
The second line contains $n$ integers $a_1, \ldots, a_n$ ($-10^9 \le a_i \le 10^9$).

## Output

Print one integer: the maximum value of $a_i \cdot a_j$ over all $i \ne j$.

### Example 1

**Input**

```
4
1 5 3 2
```

**Output**

```
15
```

### Example 2

**Input**

```
3
-1 2 3
```

**Output**

```
6
```
