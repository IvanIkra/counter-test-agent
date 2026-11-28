"""TL calibration: how much slower (or faster) the judge is than this machine, per language.

Data points are TL submissions: the local running time of the submitted input (from its FOUND
event) and the judge's verdict. With threshold T and local time t, a confirmed TL hack means the
judge is at least T/t times slower (lower bound); a TL candidate the judge did not count means it
is at most T/t times slower (upper bound). Inputs that hit the local timeout give no exact time and
are skipped.

python3 -m hacker tlcal   -> table + work/tl_calibration.json, read by pipeline.judge_speed()
"""
import json
import re
import zipfile

from . import config, passport

# Judge speed factor used when there is no calibration file (estimated on the online stage).
# C++ was confirmed as TL at 0.49 of the threshold locally, so the judge is >= 2x slower for it;
# the factor is capped below that because it rests on few points. Python points contradict each
# other (the speed ratio depends on the workload), so Python keeps factor 1.
DEFAULT_SPEED = {"cpp17": 1.5}
SPEED_CAP = 1.5


def _local_secs(verdict):
    m = re.search(r"TL\??\((?:local )?([\d.]+)s\)", verdict or "")
    return float(m.group(1)) if m else None


def points(work=None):
    """[(language, id, threshold, local secs, judge hacked?)] for every judged TL submission."""
    w = passport._work(work)
    probs = {p["id"]: p for p in json.loads((w / "problems.json").read_text()).get("problems", [])}
    recs = passport._records(w)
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
                out.append((p.get("language", "?"), sid, thr, secs, passport._hacked(verdict)))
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
    out = ["| Language | Solution | Threshold, s | Local, s | Judge |", "|---|---|---|---|---|"]
    out += [f"| {l} | {sid} | {thr} | {secs:.2f} | {'TL' if ok else 'not TL'} |" for l, sid, thr, secs, ok in pts]
    out += ["", "| Language | Judge slower than local: at least | at most | Factor used | Status |", "|---|---|---|---|---|"]
    fmt = lambda v: "-" if v is None else f"{v:.2f}x"
    out += [f"| {l} | {fmt(e['lower'])} | {fmt(e['upper'])} | {e['speed']} | {e['status']} |" for l, e in est.items()]
    print("\n".join(out))
    f = passport._work(work) / "tl_calibration.json"
    # a language without a confirmed TL hack keeps its built-in default
    f.write_text(json.dumps({l: e["speed"] for l, e in est.items() if e["hacks"]}, indent=1))
    print(f"\n-> {f}")
