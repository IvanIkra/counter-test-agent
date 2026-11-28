#include <bits/stdc++.h>
using namespace std;
int main() {
    int n;
    scanf("%d", &n);
    vector<int> p(n + 1);
    for (int i = 1; i <= n; i++) scanf("%d", &p[i]);
    vector<char> seen(100000, 0);
    int cycles = 0;
    for (int i = 1; i <= n; i++) {
        if (seen.at(i)) continue;
        cycles++;
        for (int j = i; !seen.at(j); j = p[j]) seen.at(j) = 1;
    }
    printf("%d\n", cycles);
}
