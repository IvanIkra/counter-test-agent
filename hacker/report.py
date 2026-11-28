"""Per-strategy report for the defense, built from the event log.

python3 -m hacker report [--log work/log.jsonl] [--state work/state.json] [--out FILE]

Reads the log strictly by docs/LOG_FORMAT.md and prints Markdown tables:
  - first confirmed hacks and misses per strategy
  - model calls and tokens per strategy (problem artifacts as one shared row)
  - time to hack per solution
  - timeline of confirmed hacks
  - artifact self-checks

Which solution is hacked: state.json `confirmed` when the file exists, else CONFIRMED events.
Which strategy hacked it: the hack passport (hacker/passport.py, exact submitted bytes) when the
submission archive (outbox/ next to the log) is available; otherwise the LOG_FORMAT rule (the last
FOUND before the submission that the CONFIRMED belongs to); otherwise candidates/<id>.json; otherwise
the last FOUND. Standard library only.
"""
import argparse
import contextlib
import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path

from . import config

# Pipeline order: cheap first. Unknown strategies are listed after these.
STRATEGY_ORDER = ["cross", "stress", "pstress", "analyze", "targeted", "tle", "tle_sweep", "agent", "slowest"]
ARTIFACT_TAGS = {"validator", "checker", "gen"}
ARTIFACTS_ROW = "artifacts (shared)"


# ---------- reading ----------

def _time(rec):
    try:
        return dt.datetime.strptime(rec.get("ts", ""), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def load_log(path):
    """Return (records, broken_lines). Each record gets `event` (legacy `kind` fallback) and `_t`."""
    recs, broken = [], 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError:
                broken += 1
                continue
            if not isinstance(r, dict):
                broken += 1
                continue
            name = r.get("event") or r.get("kind")
            if not isinstance(name, str):
                broken += 1
                continue
            r["event"] = name
            r["_t"] = _time(r)
            r["_i"] = len(recs)
            recs.append(r)
    return recs, broken


def confirmed_ids(recs, state_path):
    """state.json is the authority; without it, CONFIRMED events."""
    if state_path and Path(state_path).exists():
        try:
            return set(json.loads(Path(state_path).read_text()).get("confirmed", [])), "state"
        except (ValueError, AttributeError):
            pass
    return {r.get("id") for r in recs if r["event"] == "CONFIRMED" and r.get("id")}, "log"


def base_strategy(strategy):
    return str(strategy or "?").split(":")[0]


def tag_strategy(tag):
    """`<group>:<artifact>` or `<id>:<strategy>` -> base strategy or ARTIFACTS_ROW."""
    tag = str(tag or "")
    if ":" not in tag:
        return "other"
    owner, what = tag.split(":", 1)
    for suffix in ("_repair", "_debug"):
        if what.endswith(suffix):
            what = what[: -len(suffix)]
    if "-" not in owner and what in ARTIFACT_TAGS:
        return ARTIFACTS_ROW
    return what or "other"


def _sid_key(sid):
    try:
        return tuple(int(x) for x in str(sid).split("-"))
    except ValueError:
        return (10**9, str(sid))


def _strategy_key(name):
    return (STRATEGY_ORDER.index(name), name) if name in STRATEGY_ORDER else (len(STRATEGY_ORDER), name)


# ---------- attribution ----------

@contextlib.contextmanager
def _passport_on(work_dir):
    """hacker/passport.py reads config.WORK; point it at the archive next to the log for one call."""
    from . import passport
    old = config.WORK, passport.OUTBOX
    config.WORK, passport.OUTBOX = Path(work_dir), Path(work_dir) / "outbox"
    try:
        yield passport
    finally:
        config.WORK, passport.OUTBOX = old


def passport_rows(log_path):
    """Hack passport rows by id: rebuilt from the submission archive (outbox/ next to the log), else
    the saved passport.json next to the log, else {}."""
    work_dir = Path(log_path).parent
    if Path(log_path).name == "log.jsonl" and (work_dir / "outbox").is_dir():
        try:
            with _passport_on(work_dir) as passport:
                rows, _ = passport.build()
            return {r["id"]: r for r in rows}
        except Exception as e:  # the archive may be partial; fall through
            print(f"note: hack passport unavailable ({e!r})")
    saved = work_dir / "passport.json"
    if saved.exists():
        try:
            return {r["id"]: r for r in json.loads(saved.read_text()).get("hacks", [])}
        except (ValueError, AttributeError, KeyError, TypeError):
            pass
    return {}


def attribute(recs, confirmed, log_path):
    """Return {sid: hack dict} for confirmed solutions: strategy, FOUND record, confirm time, source."""
    last_sub = {}       # sid -> index of the latest `submitted` that contains it
    confirm = {}        # sid -> (CONFIRMED record, index of its submission)
    for r in recs:
        if r["event"] == "submitted":
            for sid in r.get("ids") or []:
                last_sub[sid] = r["_i"]
        elif r["event"] == "CONFIRMED" and r.get("id") in confirmed and r["id"] not in confirm:
            confirm[r["id"]] = (r, last_sub.get(r["id"]))
    found = defaultdict(list)
    for r in recs:
        if r["event"] == "FOUND" and r.get("id"):
            found[r["id"]].append(r)

    pp = passport_rows(log_path)
    cand_dir = Path(log_path).parent / "candidates"
    hacks = {}
    for sid in confirmed:
        conf_rec, sub_i = confirm.get(sid, (None, None))
        src, f = None, None
        if sub_i is not None:
            before = [x for x in found[sid] if x["_i"] < sub_i]
            f = before[-1] if before else None
            src = "log" if f else None
        if sid in pp and pp[sid].get("strategy", "?") != "?":
            strategy, src = pp[sid]["strategy"], "passport"
            same = [x for x in found[sid] if x.get("strategy") == strategy and (f is None or x["_i"] <= f["_i"])]
            f = same[-1] if same else f
        elif f is not None:
            strategy = f.get("strategy", "?")
        elif (cand_dir / f"{sid}.json").exists():
            try:
                strategy = json.loads((cand_dir / f"{sid}.json").read_text()).get("strategy", "?")
            except ValueError:
                strategy = "?"
            src = "candidate"
            f = next((x for x in reversed(found[sid]) if x.get("strategy") == strategy), None)
        elif found[sid]:
            f = found[sid][-1]
            strategy, src = f.get("strategy", "?"), "last FOUND"
        else:
            strategy, src = "?", "none"
        hacks[sid] = {"id": sid, "strategy": strategy, "base": base_strategy(strategy), "found": f,
                      "confirmed_at": conf_rec["_t"] if conf_rec else None, "source": src}
    return hacks


def search_time(recs, sid, found):
    """(seconds, rounds) of the search that produced `found`: its attack_done, else the gap from the
    first record of that search attempt (after the previous attack_done for sid) to the FOUND."""
    if found is None:
        return None, None
    for r in recs[found["_i"]:]:
        if r["event"] == "attack_done" and r.get("id") == sid:
            if r.get("hacked"):
                return r.get("secs"), r.get("rounds")
            break
    start = None
    for r in recs[: found["_i"]]:
        if r["event"] == "attack_done" and r.get("id") == sid:
            start = None
        elif start is None and (r.get("id") == sid or str(r.get("tag", "")).startswith(f"{sid}:")):
            start = r
    if start and start["_t"] and found["_t"]:
        return int((found["_t"] - start["_t"]).total_seconds()), None
    return None, None


# ---------- tables ----------

def _table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return out


def _fmt_t(t, with_date):
    if t is None:
        return "?"
    return t.strftime("%Y-%m-%d %H:%M:%S" if with_date else "%H:%M:%S")


def _n(x):
    return f"{x:,}"


def build(log_path, state_path):
    recs, broken = load_log(log_path)
    confirmed, conf_src = confirmed_ids(recs, state_path)
    hacks = attribute(recs, confirmed, log_path)
    return {"recs": recs, "broken": broken, "confirmed": confirmed, "confirmed_source": conf_src, "hacks": hacks}


def strategy_rows(data):
    recs, hacks = data["recs"], data["hacks"]
    wins = Counter(h["base"] for h in hacks.values())
    misses = Counter(r.get("strategy") for r in recs if r["event"] == "strategy_miss" and r.get("strategy"))
    founds = Counter(base_strategy(r.get("strategy")) for r in recs if r["event"] == "FOUND")
    calls, ptok, ctok = Counter(), Counter(), Counter()
    for r in recs:
        if r["event"] == "llm":
            s = tag_strategy(r.get("tag"))
            calls[s] += 1
            ptok[s] += r.get("prompt_tokens") or 0
            ctok[s] += r.get("completion_tokens") or 0
    names = sorted(set(wins) | set(misses) | set(founds) | (set(calls) - {ARTIFACTS_ROW, "other"}), key=_strategy_key)
    return names, wins, misses, founds, calls, ptok, ctok


def to_markdown(data, log_path):
    recs, hacks, confirmed = data["recs"], data["hacks"], data["confirmed"]
    times = [r["_t"] for r in recs if r["_t"]]
    with_date = len({t.date() for t in times}) > 1
    names, wins, misses, founds, calls, ptok, ctok = strategy_rows(data)
    seen = {r["id"] for r in recs if r.get("id") and "-" in str(r.get("id"))}
    seen |= {str(r.get("tag")).split(":")[0] for r in recs if r["event"] == "llm" and "-" in str(r.get("tag", "")).split(":")[0]}
    not_hacked = sorted(seen - confirmed, key=_sid_key)
    total_p, total_c = sum(ptok.values()), sum(ctok.values())

    out = ["# Strategy report", "",
           f"Generated by `python3 -m hacker report` from `{Path(log_path).name}`. Read by `docs/LOG_FORMAT.md`; "
           "per-hack provenance (exact test bytes, sha1) is in `docs/HACKS.md` (`python3 -m hacker passport`).", "",
           f"- Confirmed hacks: **{len(confirmed)}** (source: {'state.json' if data['confirmed_source'] == 'state' else 'CONFIRMED events'})",
           f"- Not hacked (seen in the log): {', '.join(not_hacked) if not_hacked else 'none'}",
           f"- Model calls: {_n(sum(calls.values()))}, tokens: {_n(total_p)} input + {_n(total_c)} output",
           f"- Quota waits: {sum(1 for r in recs if r['event'] == 'llm_quota_wait')}, "
           f"model errors: {sum(1 for r in recs if r['event'] == 'llm_error')}",
           f"- Log: {len(recs)} records, {data['broken']} broken line(s) skipped"
           + (f", {_fmt_t(min(times), True)} .. {_fmt_t(max(times), True)}" if times else ""), ""]

    out += ["## Hacks per strategy", "",
            "First confirmed hack of each solution, counted once. `Local finds` counts every FOUND "
            "(including ones the judge rejected); `Misses` counts strategy runs that found nothing.", ""]
    rows = []
    for s in names:
        share = f"{100 * wins[s] / len(hacks):.0f}%" if hacks else "-"
        rows.append([f"`{s}`", wins[s], share, founds[s], misses[s]])
    rows.append(["**total**", len(hacks), "100%" if hacks else "-", sum(founds.values()), sum(misses.values())])
    out += _table(["Strategy", "Hacks", "Share", "Local finds", "Misses"], rows) + [""]

    out += ["## Model cost per strategy", "",
            "`llm` records grouped by the tag suffix (`_repair` / `_debug` folded into the base strategy). "
            "Validator, checker and generators are a shared per-problem cost.", ""]
    rows = []
    for s in names + [x for x in (ARTIFACTS_ROW, "other") if calls[x]]:
        tok = ptok[s] + ctok[s]
        per_hack = _n(tok // wins[s]) if wins.get(s) else "-"
        share = f"{100 * tok / (total_p + total_c):.0f}%" if total_p + total_c else "-"
        rows.append([f"`{s}`" if s != ARTIFACTS_ROW else s, calls[s], _n(ptok[s]), _n(ctok[s]), share, per_hack])
    rows.append(["**total**", sum(calls.values()), _n(total_p), _n(total_c), "100%", "-"])
    out += _table(["Strategy", "Calls", "Input tokens", "Output tokens", "Token share", "Tokens per hack"], rows) + [""]

    out += ["## Time to hack per solution", "",
            "`Search` is `attack_done.secs` of the run that found the test (or the gap from the start of that "
            "search to the FOUND). `Found -> confirmed` includes waiting for the 30 s submission slot.", ""]
    rows = []
    for sid in sorted(hacks, key=_sid_key):
        h = hacks[sid]
        f = h["found"]
        secs, rounds = search_time(recs, sid, f)
        delay = "?"
        if f and f["_t"] and h["confirmed_at"]:
            delay = f"{int((h['confirmed_at'] - f['_t']).total_seconds())} s"
        rows.append([sid, f"`{h['strategy']}`", f.get("verdict", "?") if f else "?",
                     f"{secs} s" if secs is not None else "?", rounds if rounds is not None else "?",
                     _fmt_t(f["_t"] if f else None, with_date), delay, h["source"]])
    out += _table(["Solution", "Strategy", "Local verdict", "Search", "Rounds", "Found", "Found -> confirmed", "Attributed by"], rows)
    secs_list = sorted(s for s in (search_time(recs, sid, hacks[sid]["found"])[0] for sid in hacks) if s is not None)
    if secs_list:
        out += ["", f"Search time: median {secs_list[len(secs_list) // 2]} s, max {secs_list[-1]} s "
                    f"over {len(secs_list)} solutions."]
    out += [""]

    out += ["## Timeline of confirmed hacks", ""]
    timed = sorted((h for h in hacks.values() if h["confirmed_at"]), key=lambda h: (h["confirmed_at"], _sid_key(h["id"])))
    rows, total = [], 0
    for t, group in _group_by_time(timed):
        total += len(group)
        per = Counter(h["base"] for h in group)
        rows.append([_fmt_t(t, with_date), ", ".join(h["id"] for h in group),
                     ", ".join(f"`{k}` x{v}" for k, v in sorted(per.items(), key=lambda kv: _strategy_key(kv[0]))),
                     total])
    out += _table(["Confirmed at", "Solutions", "Strategies", "Total"], rows)
    untimed = sorted((h["id"] for h in hacks.values() if not h["confirmed_at"]), key=_sid_key)
    if untimed:
        out += ["", f"No CONFIRMED event in the log (synced from the server's progress): {', '.join(untimed)}."]
    out += [""]

    out += ["## Artifact self-checks", "",
            "Attempts per problem artifact and how many passed the self-check (`docs/LOG_FORMAT.md`, `artifact`).", ""]
    rows = []
    art = [r for r in recs if r["event"] == "artifact"]
    for kind, ok_field in (("validator", "accepts_samples"), ("checker", "self_check")):
        a = [r for r in art if r.get("kind") == kind and ok_field in r]
        rows.append([kind, len(a), sum(1 for r in a if r.get(ok_field)),
                     sum(1 for r in recs if r["event"] == "artifact_missing" and r.get("kind") == kind)])
    g = [r for r in art if r.get("kind") == "gen"]
    rows.append(["gen (>= 5/10 valid)", len(g), sum(1 for r in g if (r.get("valid_of_10") or 0) >= 5),
                 sum(1 for r in recs if r["event"] == "artifact_missing" and r.get("kind") == "gen")])
    out += _table(["Artifact", "Attempts", "Passed", "Missing after all attempts"], rows)
    last = {}
    for r in recs:
        if r["event"] == "artifact" and r.get("kind") == "checker":
            last[r.get("group")] = "unique answer" if r.get("unique") is True else (
                "checker passed" if r.get("self_check") else last.get(r.get("group"), "checker failed"))
        elif r["event"] == "artifact_missing" and r.get("kind") == "checker":
            last[r.get("group")] = "no checker, WA not trusted" if r.get("forced") else "no checker"
    decided = Counter(last.values())
    rep = [r for r in g if (r.get("repair") or 0) > 0]
    out += ["", "Last checker decision per problem: "
                + (", ".join(f"{v} {k}" for k, v in sorted(decided.items())) or "none") + ". "
                f"Generator repair attempts: {len(rep)}, passed: {sum(1 for r in rep if (r.get('valid_of_10') or 0) >= 5)}. "
                f"Artifact sets reused from earlier runs: {sum(1 for r in recs if r['event'] == 'artifacts_reused')}."]
    return "\n".join(out) + "\n"


def _group_by_time(hacks):
    groups = []
    for h in hacks:
        if groups and groups[-1][0] == h["confirmed_at"]:
            groups[-1][1].append(h)
        else:
            groups.append((h["confirmed_at"], [h]))
    return groups


def main(argv=None):
    p = argparse.ArgumentParser(prog="hacker report", description=__doc__.split("\n")[0])
    p.add_argument("--log", default=str(config.WORK / "log.jsonl"))
    p.add_argument("--state", default=str(config.WORK / "state.json"))
    p.add_argument("--out", default="", help="write Markdown to this file instead of stdout")
    a = p.parse_args(argv)
    run(a.log, a.state, a.out)


def run(log, state, out=""):
    md = to_markdown(build(log, state), log)
    if out:
        Path(out).write_text(md, encoding="utf-8")
        print(f"report -> {out}")
    else:
        print(md, end="")


if __name__ == "__main__":
    main()
