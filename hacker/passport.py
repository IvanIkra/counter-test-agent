"""Hack passport: provenance of every confirmed hack, built from the run artifacts.

For each submission archived in work/outbox (batch_HHMMSS.zip + .result.json) and each solution
the judge marked HACKED, it records the exact submitted test (size, sha1), the FOUND event that
produced it (strategy, local verdict, time) and the model tokens spent on that solution.

python3 -m hacker passport              -> docs/HACKS.md and work/passport.json
python3 -m hacker passport --archive    -> also work/evidence.zip (sanitised log, Qwen artifacts,
                                           submitted archives and verdicts; no key, no local paths)
"""
import datetime as dt
import hashlib
import json
import os
import zipfile
from pathlib import Path

from . import config

OUTBOX = config.WORK / "outbox"  # unused here: pass work= instead; kept for older callers

ARTIFACT_BY_STRATEGY = {
    "stress": "random generator written by Qwen (work/groups/<g>/gen*.py)",
    "pstress": "random generator written by Qwen, parallel run",
    "targeted": "bug-targeted generator written by Qwen (tg_<id>.py)",
    "analyze": "input proposed by Qwen after reading the wrong code",
    "tle": "worst-case generator written by Qwen (tle_<id>*.py)",
    "tle_sweep": "parameterised generator written by Qwen, grid point chosen by timing (sweep_<id>_*.py)",
    "cross": "input found by the system for a sibling solution of the same problem",
    "slowest": "slowest valid input seen by the system",
    "agent": "Qwen tool-calling agent",
}


def _work(work):
    return Path(work) if work is not None else config.WORK


def _records(work=None):
    f = _work(work) / "log.jsonl"
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        r["event"] = r.get("event") or r.get("kind")
        r["_t"] = dt.datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S")
        out.append(r)
    return out


def _hacked(value):
    if isinstance(value, list):
        return bool(value) and value[-1] == "HACKED"
    return value == "HACKED"


def _submissions(work=None):
    """Yield (time, zip path, results dict) for every judged submission, oldest first."""
    for res in sorted((_work(work) / "outbox").glob("batch_*.result.json")):
        z = res.with_name(res.name.replace(".result.json", ".zip"))
        data = json.loads(res.read_text() or "null")
        if not data or not z.exists():
            continue
        day = dt.date.fromtimestamp(z.stat().st_mtime)
        hhmmss = z.stem.split("_")[1]
        t = dt.datetime.combine(day, dt.time(int(hhmmss[:2]), int(hhmmss[2:4]), int(hhmmss[4:])))
        yield t, z, data.get("results", {})


def build(work=None):
    """Passport rows and summary for the run directory `work` (default: config.WORK)."""
    recs = _records(work)
    rows = {}
    for t, z, results in _submissions(work):
        with zipfile.ZipFile(z) as zf:
            for sid, verdict in results.items():
                if not _hacked(verdict) or sid in rows:
                    continue
                test = zf.read(f"{sid}.in")
                found = [r for r in recs if r["event"] == "FOUND" and r.get("id") == sid
                         and r["_t"] <= t and r.get("bytes") in (len(test), len(test.decode("utf-8", "replace")))]
                src = found[-1] if found else {}
                group = sid.split("-")[0]
                tok = lambda pref: sum((r.get("prompt_tokens") or 0) + (r.get("completion_tokens") or 0)
                                       for r in recs if r["event"] == "llm" and r["_t"] <= t
                                       and str(r.get("tag", "")).startswith(pref))
                strategy = src.get("strategy", "?")
                rows[sid] = {
                    "id": sid,
                    "hacked_at": t.strftime("%H:%M:%S"),
                    "found_at": src["ts"][11:] if src else "?",
                    "strategy": strategy,
                    "source": ARTIFACT_BY_STRATEGY.get(strategy.split(":")[0], "?"),
                    "local_verdict": src.get("verdict", "?"),
                    "bytes": len(test),
                    "sha1": hashlib.sha1(test).hexdigest()[:12],
                    "submission": z.name,
                    "tokens_solution": tok(f"{sid}:"),
                    "tokens_problem_artifacts": tok(f"{group}:"),
                }
    order = sorted(rows.values(), key=lambda r: tuple(map(int, r["id"].split("-"))))
    llm = [r for r in recs if r["event"] == "llm"]
    summary = {
        "hacks": len(order),
        "model_calls": len(llm),
        "prompt_tokens": sum(r.get("prompt_tokens") or 0 for r in llm),
        "completion_tokens": sum(r.get("completion_tokens") or 0 for r in llm),
        "submissions": sum(1 for _ in _submissions(work)),
        "by_strategy": {},
    }
    for r in order:
        base = r["strategy"].split(":")[0]
        summary["by_strategy"][base] = summary["by_strategy"].get(base, 0) + 1
    return order, summary


def to_markdown(rows, summary):
    out = ["# Hack passport", "",
           "Provenance of every confirmed hack of the online stage, generated by `python3 -m hacker passport`",
           "from the run log, the archived submissions and the judge verdicts. Every submitted test was",
           "produced by the system (Qwen-written artifacts + harness); none was written by hand.", "",
           f"- Confirmed hacks: **{summary['hacks']}**",
           f"- Judged submissions: {summary['submissions']}",
           f"- Model calls: {summary['model_calls']}, tokens: {summary['prompt_tokens']:,} prompt + "
           f"{summary['completion_tokens']:,} completion", "",
           "| Strategy | Hacks |", "|---|---|"]
    for k, v in sorted(summary["by_strategy"].items(), key=lambda kv: -kv[1]):
        out.append(f"| `{k}` | {v} |")
    out += ["", "Strategy sources:", ""]
    for k in sorted(summary["by_strategy"]):
        out.append(f"- `{k}`: {ARTIFACT_BY_STRATEGY.get(k, '?')}")
    out += ["", "| Solution | Found | Hacked | Strategy | Local verdict | Test bytes | sha1 | Tokens (solution / problem artifacts) |",
            "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['id']} | {r['found_at']} | {r['hacked_at']} | `{r['strategy']}` | {r['local_verdict']} | "
                   f"{r['bytes']:,} | `{r['sha1']}` | {r['tokens_solution']:,} / {r['tokens_problem_artifacts']:,} |")
    out += ["", "Times are local (MSK). \"Found\" is the FOUND event that produced the exact submitted bytes;",
            "\"Hacked\" is when the judged submission was sent. Tokens are cumulative up to the hack."]
    return "\n".join(out) + "\n"


def _sanitise(text):
    for p in (str(config.ROOT), os.path.expanduser("~")):
        text = text.replace(p, "<repo>" if p == str(config.ROOT) else "~")
    return text


def archive(path, work=None):
    """Evidence bundle: sanitised log, Qwen artifacts, submitted archives and verdicts."""
    w = _work(work)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("log.jsonl", _sanitise((w / "log.jsonl").read_text(encoding="utf-8")))
        for f in ("state.json", "passport.json"):
            if (w / f).exists():
                z.writestr(f, _sanitise((w / f).read_text()))
        for f in sorted((w / "outbox").iterdir()):
            z.write(f, f"submissions/{f.name}")
        for f in sorted((w / "groups").rglob("*")):
            if f.is_file() and "bin" not in f.parts:
                rel = f.relative_to(w)
                z.writestr(str(rel), _sanitise(f.read_text(encoding="utf-8", errors="replace")))
        for f in sorted((w / "candidates").glob("*.json")):
            z.write(f, f"candidates/{f.name}")


def main(make_archive=False):
    rows, summary = build()
    (config.WORK / "passport.json").write_text(json.dumps({"summary": summary, "hacks": rows}, indent=1))
    md = config.ROOT / "docs" / "HACKS.md"
    md.write_text(to_markdown(rows, summary))
    print(f"{summary['hacks']} hacks -> {md}")
    if make_archive:
        out = config.WORK / "evidence.zip"
        archive(out)
        print(f"evidence -> {out} ({out.stat().st_size // 1024} KiB)")
