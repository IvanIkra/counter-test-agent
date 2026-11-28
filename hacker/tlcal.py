"""TL calibration: how much slower (or faster) the judge is than this machine, per language.

Speeds are kept in REFERENCE units, so they carry over to another machine (another CPU, compiler,
Python version or power mode): a short fixed benchmark per language measures this machine against
the reference machine the built-in factors were estimated on, and every local time is rescaled.

Data points are TL submissions: the local running time of the submitted input (from its FOUND
event) and the judge's verdict. With threshold T and local time t, a confirmed TL hack means the
judge is at least T/t times slower (lower bound); a TL candidate the judge did not count means it
is at most T/t times slower (upper bound). Inputs that hit the local timeout give no exact time and
are skipped.

python3 -m hacker tlcal   -> table + work/tl_calibration.json, read by pipeline.judge_speed()
"""
import json
import math
import re
import zipfile

from . import config, passport, runner
from .log import log_event

# Judge speed factor (how many times slower the judge is) on the REFERENCE machine, used when there
# is no calibration file. Estimated on the online stage: C++ was confirmed as TL at 0.49 of the
# threshold locally, so the judge is >= 2x slower for it; capped below that because it rests on few
# points. Python points contradict each other (the ratio depends on the workload): factor 1.
DEFAULT_SPEED = {"cpp17": 1.5}
SPEED_CAP = 1.5

# Benchmark programs: C++ arithmetic with random memory access; Python interpreter overhead
# (loops, dicts) and big-integer arithmetic, which ran at different judge/local ratios on 9-3.
BENCH = {
    "cpp17": ("cpp17", r"""#include <cstdio>
#include <vector>
int main() {
    const unsigned N = 1u << 22;
    std::vector<unsigned> a(N);
    unsigned x = 1;
    long long s = 0;
    for (int r = 0; r < 60; r++)
        for (unsigned i = 0; i < N; i++) {
            x = x * 1103515245u + 12345u;
            a[(x >> 8) & (N - 1)] += x;
            s += a[i] ^ (i * 7);
        }
    std::printf("%lld\n", s);
}
"""),
    "python3": ("python3", """d = {}
s = 0
for i in range(2_000_000):
    k = i % 1000
    d[k] = d.get(k, 0) + i
    s += (i * 3) ^ k
print(s, len(d))
"""),
    "python3_bigint": ("python3", """a, b = 0, 1
for _ in range(120_000):
    a, b = b, a + b
x = 3 ** 250_000
print(len(str(a)), len(str(x * x)))
"""),
}
# Benchmark seconds on the reference machine (where DEFAULT_SPEED and the online-stage data come from):
# Apple M2 laptop, Apple clang 16 -O2, CPython 3.14, low power mode off; median of 3 measurements.
REF_BENCH = {"cpp17": 0.359, "python3": 0.398, "python3_bigint": 0.262}


def measure(repeats=4):
    """Benchmark seconds of this machine per key (best of `repeats` after one warm-up run)."""
    out = {}
    d = config.WORK / "bench"
    for key, (lang, src) in BENCH.items():
        try:
            argv = runner.build(src, lang, d)
        except Exception:
            continue  # no compiler: this language stays unscaled
        runner.run(argv, "", 60)
        ts = [runner.run(argv, "", 60) for _ in range(repeats)]
        if all(r.status == "OK" for r in ts):
            out[key] = round(min(r.secs for r in ts), 3)
    return out


def machine_speed(bench, language):
    """How many times faster than the reference machine `bench` is for `language` (1 = same)."""
    def ratio(key):
        ref, now = REF_BENCH.get(key), bench.get(key)
        return ref / now if ref and now else None
    if language.startswith("python"):
        rs = [r for r in (ratio("python3"), ratio("python3_bigint")) if r]
        return math.prod(rs) ** (1 / len(rs)) if rs else 1.0
    return ratio("cpp17") or 1.0 if language.startswith("cpp") else 1.0


def log_bench(bench):
    speeds = {lang: round(machine_speed(bench, lang), 2) for lang in ("cpp17", "python3")}
    log_event("machine_bench", bench=bench, speed_vs_ref=speeds)
    slow = {lang: v for lang, v in speeds.items() if v < 0.75}
    if slow:
        log_event("warn", msg=f"this machine is slower than the reference machine: {slow}; TL factors are rescaled")
    return speeds


def _local_secs(verdict):
    m = re.search(r"TL\??\((?:local )?([\d.]+)s\)", verdict or "")
    return float(m.group(1)) if m else None


def points(work=None):
    """[(language, id, threshold, local secs in reference units, judge hacked?)] for every judged TL
    submission. A local time is rescaled by the machine_bench of the run that measured it; records
    without one (the online stage) were measured on the reference machine."""
    w = passport._work(work)
    probs = {p["id"]: p for p in json.loads((w / "problems.json").read_text()).get("problems", [])}
    recs = passport._records(w)
    benches = [(r["_t"], r.get("bench") or {}) for r in recs if r["event"] == "machine_bench"]
    out, seen = [], set()
    for t, z, results in passport._submissions(w):
        with zipfile.ZipFile(z) as zf:
            for sid, verdict in results.items():
                if sid not in probs or f"{sid}.in" not in zf.namelist():
                    continue
                data = zf.read(f"{sid}.in")
                found = [r for r in recs if r["event"] == "FOUND" and r.get("id") == sid and r["_t"] <= t
                         and r.get("bytes") in (len(data), len(data.decode("utf-8", "replace")))]
                secs = _local_secs(found[-1].get("verdict")) if found else None
                if secs is None:
                    continue
                key = (sid, hash(data))
                if key in seen:
                    continue
                seen.add(key)
                p = probs[sid]
                thr = float(p.get("tl_threshold_seconds") or p.get("time_limit_seconds") or 2)
                if secs >= max(thr * 2.5, 3) * 0.98:
                    continue  # local timeout: the real time is unknown
                lang = p.get("language", "?")
                bench = next((b for bt, b in reversed(benches) if bt <= found[-1]["_t"]), {})
                out.append((lang, sid, thr, round(secs * machine_speed(bench, lang), 3), passport._hacked(verdict)))
    return out


def estimate(pts):
    """{language: {"lower", "upper", "hacks", "misses", "speed", "status"}}."""
    res = {}
    for lang in sorted({p[0] for p in pts}):
        hacked = [thr / secs for l, _, thr, secs, ok in pts if l == lang and ok]
        missed = [thr / secs for l, _, thr, secs, ok in pts if l == lang and not ok]
        lower = max(hacked) if hacked else None
        upper = min(missed) if missed else None
        if lower is None:
            speed, status = 1.0, "no confirmed TL hack"
        elif upper is not None and lower > upper:
            speed, status = 1.0, "inconsistent: the ratio depends on the input"
        else:
            speed, status = min(max(lower, 1.0), SPEED_CAP), "ok"
            if upper is not None and upper < 1.0:
                speed, status = max(upper, 0.5), "ok, judge faster"
        res[lang] = {"lower": lower, "upper": upper, "hacks": len(hacked), "misses": len(missed),
                     "speed": round(speed, 2), "status": status}
    return res


def main(work=None):
    pts = points(work)
    est = estimate(pts)
    out = ["Local times in reference-machine seconds.", "",
           "| Language | Solution | Threshold, s | Local, s | Judge |", "|---|---|---|---|---|"]
    out += [f"| {l} | {sid} | {thr} | {secs:.2f} | {'TL' if ok else 'not TL'} |" for l, sid, thr, secs, ok in pts]
    out += ["", "| Language | Judge slower than the reference machine: at least | at most | Factor | Status |",
            "|---|---|---|---|---|"]
    fmt = lambda v: "-" if v is None else f"{v:.2f}x"
    out += [f"| {l} | {fmt(e['lower'])} | {fmt(e['upper'])} | {e['speed']} | {e['status']} |" for l, e in est.items()]
    print("\n".join(out))
    f = passport._work(work) / "tl_calibration.json"
    # a language without a confirmed TL hack keeps its built-in default
    f.write_text(json.dumps({l: e["speed"] for l, e in est.items() if e["hacks"]}, indent=1))
    bench = measure()
    speeds = log_bench(bench)
    print(f"\n-> {f} (reference units)\nThis machine vs the reference: {speeds}; benchmark seconds {bench}")
