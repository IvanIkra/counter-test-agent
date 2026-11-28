#include <bits/stdc++.h>
using namespace std;
int main() {
    int n;
    long long s;
    scanf("%d %lld", &n, &s);
    vector<long long> a(n);
    for (auto &x : a) scanf("%lld", &x);
    sort(a.begin(), a.end());
    int i = 0, j = n - 1;
    while (i < j) {
        long long t = a[i] + a[j];
        if (t == s) {
            printf("%d %d\n", i + 1, j + 1);
            return 0;
        }
        if (t < s) i++;
        else j--;
    }
    printf("-1\n");
}
