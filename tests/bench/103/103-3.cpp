#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, m;
    scanf("%d %d", &n, &m);
    vector<vector<pair<int, long long>>> g(n + 1);
    for (int i = 0; i < m; i++) {
        int u, v;
        long long w;
        scanf("%d %d %lld", &u, &v, &w);
        g[u].push_back({v, w});
        g[v].push_back({u, w});
    }
    vector<long long> d(n + 1, LLONG_MAX);
    vector<char> inq(n + 1, 0);
    deque<int> q;
    d[1] = 0;
    q.push_back(1);
    inq[1] = 1;
    while (!q.empty()) {
        int u = q.front();
        q.pop_front();
        inq[u] = 0;
        for (auto [v, w] : g[u])
            if (d[u] + w < d[v]) {
                d[v] = d[u] + w;
                if (!inq[v]) {
                    inq[v] = 1;
                    q.push_back(v);
                }
            }
    }
    printf("%lld\n", d[n]);
}
