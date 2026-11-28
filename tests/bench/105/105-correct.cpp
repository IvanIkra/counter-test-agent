#include <bits/stdc++.h>
using namespace std;

static char buf[1 << 25];
size_t len, pos;

long long readInt() {
    while (pos < len && buf[pos] != '-' && (buf[pos] < '0' || buf[pos] > '9')) pos++;
    bool neg = false;
    if (buf[pos] == '-') neg = true, pos++;
    long long x = 0;
    while (pos < len && buf[pos] >= '0' && buf[pos] <= '9') x = x * 10 + (buf[pos++] - '0');
    return neg ? -x : x;
}

int main() {
    len = fread(buf, 1, sizeof(buf), stdin);
    int n = readInt(), q = readInt();
    vector<long long> p(n + 1, 0);
    for (int i = 1; i <= n; i++) p[i] = p[i - 1] + readInt();
    string out;
    out.reserve((size_t)q * 16);
    char tmp[24];
    while (q--) {
        int l = readInt(), r = readInt();
        int k = snprintf(tmp, sizeof(tmp), "%lld\n", p[r] - p[l - 1]);
        out.append(tmp, k);
    }
    fwrite(out.data(), 1, out.size(), stdout);
}
