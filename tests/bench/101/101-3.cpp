#include <bits/stdc++.h>
using namespace std;
int main() {
    int n;
    scanf("%d", &n);
    vector<long long> a(n);
    for (auto &x : a) scanf("%lld", &x);
    sort(a.begin(), a.end());
    long long best = 0;
    best = max(best, a[0] * a[1]);
    best = max(best, a[n - 1] * a[n - 2]);
    printf("%lld\n", best);
}
