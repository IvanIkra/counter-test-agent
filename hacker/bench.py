"""Benchmark score of a --no-submit run against the REFERENCE validators and checkers.

    HACK_WORK=DIR uv run python -m hacker run --tasks tests/bench --no-submit     # operator, uses the model
    uv run python -m hacker bench --tasks tests/bench --work DIR [--compare OTHER_DIR] [--out FILE]

For every wrong solution of every benchmark problem the candidate DIR/candidates/<id>.in is judged
with the problem's own validator.py / checker.py / author solution, never with the artifacts the
system wrote, so a lax system validator shows up as an error instead of a hack:

    hacked     valid by the reference validator, and the wrong solution crashes, exceeds the time
               limit of meta.json or gives an answer the reference checker (or exact comparison) rejects
    invalid    rejected by the reference validator, or the author solution fails on it
               (the system's validator was too lax)
    no_fail    valid, but the wrong solution passes it (noisy TL or a lenient system checker)
    missed     no candidate

Time and tokens to each hack come from DIR/log.jsonl (hacker/report.py). No model calls,
standard library only.
"""
import argparse
import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from . import config, report, runner, tasks

STATUSES = ("hacked", "invalid", "no_fail", "missed")


def _meta(d):
    f = d / "meta.json"
    return json.loads(f.read_text()) if f.exists() else {}


def _accepts(checker, inp, out, ans, td):
    files = []
    for name, text in (("in", inp), ("out", out), ("ans", ans)):
        f = Path(td, name)
        f.write_text(text)
        files.append(str(f))
    return runner.run([config.PYTHON, str(checker)] + files, "", 30).status == "OK"


def judge(problem_dir, task, sol_argv, author_argv, inp, tl, td):
    """(status, verdict, detail) of one candidate by the reference artifacts."""
    validator = problem_dir / "validator.py"
    if validator.exists():
        v = runner.run([config.PYTHON, str(validator)], inp, 60)
        if v.status != "OK":
            msg = (v.err or v.out).strip()[-200:]
            return "invalid", "", "reference validator rejects it" + (f": {msg}" if msg else "")
    ref = runner.run(author_argv, inp, max(tl * 5, 10))
    if ref.status != "OK":
        return "invalid", "", f"author solution {ref.status} on it"
    r = runner.run(sol_argv, inp, max(tl * 3, 3))
    if r.status == "TL" or r.secs > tl:
        again = runner.run(sol_argv, inp, max(tl * 3, 3))  # timing noise: both runs must be slow
        if again.status == "TL" or again.secs > tl:
            return "hacked", "TL", f"{min(r.secs, again.secs):.2f}s > {tl}s"
        r = again
    if r.status == "RE":
        return "hacked", "RE", (r.err.strip().splitlines() or [""])[-1][:200]
    checker = problem_dir / "checker.py"
    if checker.exists():
        ok = _accepts(checker, inp, r.out, ref.out, td)
    else:
        ok = runner.same_output(r.out, ref.out)
    if not ok:
        return "hacked", "WA", ""
    return "no_fail", "", f"passes in {r.secs:.2f}s"


def _log_info(work):
    """sid -> (strategy, search seconds, tokens on that solution) from the run log, if any."""
    log = Path(work) / "log.jsonl"
    if not log.exists():
        return {}, Counter()
    recs, _ = report.load_log(log)
    found = defaultdict(list)
    tokens = Counter()
    for r in recs:
        if r["event"] == "FOUND" and r.get("id"):
            found[r["id"]].append(r)
        elif r["event"] == "llm":
            owner = str(r.get("tag", "")).split(":")[0]
            tokens[owner] += (r.get("prompt_tokens") or 0) + (r.get("completion_tokens") or 0)
    info = {}
    for sid, fs in found.items():
        f = fs[-1]
        secs, _ = report.search_time(recs, sid, f)
        info[sid] = (f.get("strategy", "?"), secs, tokens.get(sid, 0))
    return info, tokens


def score(tasks_dir, work):
    """List of per-solution rows and per-problem artifact tokens for one run directory."""
    work = Path(work)
    cand = work / "candidates"
    info, tokens = _log_info(work)
    rows = []
    with tempfile.TemporaryDirectory() as td:
        bins = Path(td, "bin")
        for t in tasks.load(Path(tasks_dir)):
            d = Path(tasks_dir) / t.group
            meta = _meta(d)
            tl = float(meta.get("tl", t.tl))
            author = runner.build(t.correct.source, t.correct.language, bins)
            for w in t.wrong:
                m = meta.get("solutions", {}).get(w.id, {})
                row = {"id": w.id, "group": t.group, "class": m.get("class", "?"), "expected": m.get("expected", "?"),
                       "status": "missed", "verdict": "", "detail": "", "strategy": "", "secs": None, "tokens": None}
                f = cand / f"{w.id}.in"
                if f.exists():
                    argv = runner.build(w.source, w.language, bins)
                    row["status"], row["verdict"], row["detail"] = judge(d, t, argv, author, f.read_text(), tl, td)
                    strategy, secs, tok = info.get(w.id, (None, None, tokens.get(w.id, 0)))
                    if strategy is None and (cand / f"{w.id}.json").exists():
                        try:
                            strategy = json.loads((cand / f"{w.id}.json").read_text()).get("strategy")
                        except ValueError:
                            pass
                    row.update(strategy=strategy or "", secs=secs, tokens=tok)
                rows.append(row)
    groups = {r["group"] for r in rows}
    return rows, {g: tokens.get(g, 0) for g in groups}


def _key(sid):
    return report._sid_key(sid)


def _table(head, rows):
    return report._table(head, rows)


def _counts(rows):
    c = Counter(r["status"] for r in rows)
    return [c[s] for s in STATUSES]


def to_markdown(rows, art_tokens, work, compare=None):
    out = ["# Benchmark score", "",
           f"Run directory `{Path(work).name}`, judged by the reference validators, checkers and author "
           "solutions of each problem (`uv run python -m hacker bench`).", ""]
    hacked = sum(r["status"] == "hacked" for r in rows)
    out += [f"- Hacked: **{hacked}/{len(rows)}**; invalid candidates: {sum(r['status'] == 'invalid' for r in rows)}; "
            f"valid but not failing: {sum(r['status'] == 'no_fail' for r in rows)}; "
            f"missed: {sum(r['status'] == 'missed' for r in rows)}",
            f"- Model tokens: {sum(r['tokens'] or 0 for r in rows):,} on solutions + "
            f"{sum(art_tokens.values()):,} on problem artifacts", ""]

    out += ["## Per problem", ""]
    by_g = defaultdict(list)
    for r in rows:
        by_g[r["group"]].append(r)
    trows = []
    for g in sorted(by_g, key=lambda x: int(x) if x.isdigit() else 10**9):
        trows.append([g] + _counts(by_g[g]) + [f"{art_tokens.get(g, 0):,}"])
    trows.append(["**total**"] + _counts(rows) + [f"{sum(art_tokens.values()):,}"])
    out += _table(["Problem", "Hacked", "Invalid", "No fail", "Missed", "Artifact tokens"], trows) + [""]

    out += ["## Per bug class", ""]
    by_c = defaultdict(list)
    for r in rows:
        by_c[r["class"]].append(r)
    out += _table(["Class", "Solutions", "Hacked", "Invalid", "No fail", "Missed"],
                  [[c, len(v)] + _counts(v) for c, v in sorted(by_c.items())]) + [""]

    out += ["## Per solution", ""]
    srows = []
    for r in sorted(rows, key=lambda r: _key(r["id"])):
        verdict = r["verdict"] or "-"
        exp = r["expected"]
        if r["status"] == "hacked" and exp in ("WA", "RE", "TL") and verdict != exp:
            verdict += f" (expected {exp})"
        srows.append([r["id"], r["class"], r["status"], verdict, f"`{r['strategy']}`" if r["strategy"] else "-",
                      f"{r['secs']} s" if r["secs"] is not None else "-",
                      f"{r['tokens']:,}" if r["tokens"] is not None else "-", r["detail"] or ""])
    out += _table(["Solution", "Class", "Status", "Verdict", "Strategy", "Search", "Tokens", "Detail"], srows)

    if compare is not None:
        before = {r["id"]: r for r in compare[0]}
        out += ["", f"## Change against `{Path(compare[2]).name}`", ""]
        out += _table(["", "Hacked", "Invalid", "No fail", "Missed", "Tokens"], [
            ["before"] + _counts(compare[0]) + [f"{sum(r['tokens'] or 0 for r in compare[0]) + sum(compare[1].values()):,}"],
            ["after"] + _counts(rows) + [f"{sum(r['tokens'] or 0 for r in rows) + sum(art_tokens.values()):,}"]])
        changed = [[r["id"], before[r["id"]]["status"] if r["id"] in before else "-", r["status"]]
                   for r in sorted(rows, key=lambda r: _key(r["id"]))
                   if r["id"] not in before or before[r["id"]]["status"] != r["status"]]
        out += [""] + (_table(["Solution", "Before", "After"], changed) if changed else ["No solution changed status."])
    return "\n".join(out) + "\n"


def run(tasks_dir, work, compare=None, out=""):
    rows, art = score(tasks_dir, work)
    cmp = None
    if compare:
        crow, cart = score(tasks_dir, compare)
        cmp = (crow, cart, compare)
    md = to_markdown(rows, art, work, cmp)
    if out:
        Path(out).write_text(md, encoding="utf-8")
        print(f"bench -> {out}")
    else:
        print(md, end="")
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(prog="hacker bench", description=__doc__.split("\n")[0])
    p.add_argument("--tasks", default=str(config.ROOT / "tests" / "bench"))
    p.add_argument("--work", required=True)
    p.add_argument("--compare", default="")
    p.add_argument("--out", default="")
    a = p.parse_args(argv)
    run(a.tasks, a.work, a.compare or None, a.out)


if __name__ == "__main__":
    main()
