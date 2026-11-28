"""CLI.

python -m hacker fetch                       download problem list + limits (work/problems.json)
python -m hacker run [--tasks DIR] [--groups 1,2] [--budget 900] [--no-submit]
python -m hacker stress [--groups 9] [--workers 6] [--seconds 900]   parallel stress, no model calls
python -m hacker submit                      submit pending candidates once
python -m hacker watch                       keep submitting new candidates every 31 s
python -m hacker verify [--groups 1,2]       re-judge saved candidates (checker, isolated timing)
python -m hacker status                      show confirmed / candidates per problem
python -m hacker passport [--archive]        provenance of every confirmed hack -> docs/HACKS.md
python -m hacker report [--log P] [--state P] [--out F]   per-strategy tables for the defense
python -m hacker bench --work DIR [--tasks tests/bench] [--compare DIR2] [--out F]   benchmark score
python -m hacker tlcal                       judge vs local speed per language -> work/tl_calibration.json
"""
import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, fetch, submit, tasks
from .log import log_event


def _bench_machine():
    """Measure this machine against the TL reference before parallel work starts (quiet machine)."""
    from .pipeline import judge_speed
    judge_speed("cpp17")


def cmd_run(a):
    _bench_machine()
    all_tasks = tasks.load(Path(a.tasks))
    if a.groups:
        want = set(a.groups.split(","))
        all_tasks = [t for t in all_tasks if t.group in want]
    state = submit.load_state()
    if not a.no_submit:
        try:
            submit.sync_progress(state)
            submit.save_state(state)
        except Exception as e:
            log_event("progress_error", error=repr(e)[:200])
    done = set(state["confirmed"])
    runners = {}
    from .pipeline import TaskRunner

    def on_reject(sid):
        g = sid.split("-")[0]
        if g in runners:
            runners[g].hacked.discard(sid)

    stop = threading.Event()
    th = None
    if not a.no_submit:
        th = threading.Thread(target=submit.loop, args=(stop, on_reject), daemon=True)
        th.start()

    def one(t):
        try:
            r = TaskRunner(t, hacked={w.id for w in t.wrong if w.id in done}, budget_s=a.budget,
                           wait_confirm=not a.no_submit, reuse=not a.rebuild)
            runners[t.group] = r
            r.run()
        except Exception as e:
            log_event("task_error", group=t.group, error=repr(e)[:500])

    with ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(one, all_tasks))
    if th:
        log_event("info", msg="search finished; flushing submissions")
        submit.submit_batch(submit.load_state(), on_reject)
        stop.set()


def cmd_verify(a):
    from .pipeline import TaskRunner
    _bench_machine()
    for t in tasks.load(Path(a.tasks)):
        if a.groups and t.group not in a.groups.split(","):
            continue
        r = TaskRunner(t)
        if not r.load_artifacts():
            print(f"task {t.group}: no saved artifacts, skipped")
            continue
        r.verify_candidates()


def cmd_stress(a):
    """Zero-token parallel stress with saved generators: many workers per surviving solution."""
    from .pipeline import TaskRunner
    _bench_machine()
    st = submit.load_state()
    for t in tasks.load(Path(a.tasks)):
        if a.groups and t.group not in a.groups.split(","):
            continue
        r = TaskRunner(t, hacked=set(st["confirmed"]))
        if not r.load_artifacts() or not r.gens:
            print(f"task {t.group}: no saved generators, skipped")
            continue
        todo = [w.id for w in t.wrong if w.id not in r.hacked]
        jobs = [(sid, k) for sid in todo for k in range(a.workers)]
        modes = tuple(a.modes.split(","))
        with ThreadPoolExecutor(len(jobs) or 1) as ex:
            list(ex.map(lambda j: r.stress(j[0], r.gens, a.seconds, modes=modes, strategy="pstress"), jobs))


def cmd_status(a):
    st = submit.load_state()
    try:
        submit.sync_progress(st)
        submit.save_state(st)
    except Exception as e:
        print("progress error:", e)
    cand = {f.stem for f in (config.WORK / "candidates").glob("*.in")} if (config.WORK / "candidates").exists() else set()
    conf = set(st["confirmed"])
    print(f"confirmed {len(conf)}/50")
    import json as _j
    pt = ct = 0
    logf = config.WORK / "log.jsonl"
    for line in (logf.read_text().splitlines() if logf.exists() else []):
        r = _j.loads(line)
        if r.get("event") == "llm":
            pt += r.get("prompt_tokens") or 0
            ct += r.get("completion_tokens") or 0
    print(f"model tokens used: prompt {pt}, completion {ct}")
    for g in range(1, 11):
        row = []
        for k in range(1, 6):
            sid = f"{g}-{k}"
            row.append("✔" if sid in conf else ("?" if sid in cand else "·"))
        print(f"{g:>2}: {' '.join(row)}")


def main():
    p = argparse.ArgumentParser(prog="hacker")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch")
    r = sub.add_parser("run")
    r.add_argument("--tasks", default=str(config.ROOT / "tasks"))
    r.add_argument("--groups", default="")
    r.add_argument("--budget", type=int, default=900, help="seconds per wrong solution")
    r.add_argument("--parallel", type=int, default=10, help="tasks in parallel")
    r.add_argument("--no-submit", action="store_true")
    r.add_argument("--rebuild", action="store_true", help="ask the model for new validator/checker/generators")
    ps = sub.add_parser("stress", help="parallel zero-token stress with saved generators")
    ps.add_argument("--tasks", default=str(config.ROOT / "tasks"))
    ps.add_argument("--groups", default="")
    ps.add_argument("--workers", type=int, default=6, help="workers per surviving solution")
    ps.add_argument("--seconds", type=int, default=900)
    ps.add_argument("--modes", default="small,edge,medium")
    pp = sub.add_parser("passport", help="provenance of every confirmed hack -> docs/HACKS.md")
    pp.add_argument("--archive", action="store_true", help="also build work/evidence.zip")
    rp = sub.add_parser("report", help="per-strategy tables (hacks, tokens, time) from the event log")
    rp.add_argument("--log", default=str(config.WORK / "log.jsonl"))
    rp.add_argument("--state", default=str(config.WORK / "state.json"))
    rp.add_argument("--out", default="", help="write Markdown to this file instead of stdout")
    bp = sub.add_parser("bench", help="score a --no-submit run on tests/bench with the reference validators")
    bp.add_argument("--tasks", default=str(config.ROOT / "tests" / "bench"))
    bp.add_argument("--work", required=True, help="run directory (HACK_WORK of the run)")
    bp.add_argument("--compare", default="", help="another run directory: print the difference")
    bp.add_argument("--out", default="", help="write Markdown to this file instead of stdout")
    sub.add_parser("tlcal", help="judge vs local speed per language from TL submissions")
    sub.add_parser("submit")
    sub.add_parser("watch", help="keep submitting new candidates every 31 s")
    sub.add_parser("status")
    v = sub.add_parser("verify", help="re-judge saved candidates with current code before submitting")
    v.add_argument("--tasks", default=str(config.ROOT / "tasks"))
    v.add_argument("--groups", default="")
    a = p.parse_args()
    if a.cmd == "fetch":
        fetch.fetch_all()
    elif a.cmd == "run":
        cmd_run(a)
    elif a.cmd == "submit":
        st = submit.load_state()
        submit.sync_progress(st)
        submit.submit_batch(st)
    elif a.cmd == "stress":
        cmd_stress(a)
    elif a.cmd == "passport":
        from . import passport
        passport.main(a.archive)
    elif a.cmd == "report":
        from . import report
        report.run(a.log, a.state, a.out)
    elif a.cmd == "bench":
        from . import bench
        bench.run(a.tasks, a.work, a.compare or None, a.out)
    elif a.cmd == "tlcal":
        from . import tlcal
        tlcal.main()
    elif a.cmd == "watch":
        submit.loop(threading.Event())
    elif a.cmd == "status":
        cmd_status(a)
    elif a.cmd == "verify":
        cmd_verify(a)


if __name__ == "__main__":
    main()
