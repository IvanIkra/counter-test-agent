"""Clean-checkout check: compile every solution in a task archive and run it on the statement samples.

No model or contest server calls. Standard library only:
    uv run python tests/check_tasks.py                 # tasks/ of the repo
    uv run python tests/check_tasks.py --tasks DIR     # e.g. tests/fixtures/problems (made-up problem, used by CI)
Exit code 1 if a solution does not compile or crashes, or the author's solution disagrees with a
sample on a problem whose statement does not allow several answers.

Benchmark problems (tests/bench, with validator.py / checker.py / meta.json) are also checked:
the reference validator accepts every sample, the reference checker accepts the author's and the
sample outputs and rejects an empty output, outputs are compared by that checker, meta.json lists
exactly the wrong solutions, and no wrong solution fails a sample (a sample must not be a
counter-test).
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hacker import config, runner, samples, tasks  # noqa: E402
from hacker.pipeline import MULTI_RE  # noqa: E402


def accepts(checker, inp, out, ans, td):
    """Reference checker: checker.py INPUT OUTPUT ANSWER, exit 0 = accepted."""
    files = []
    for name, text in (("in", inp), ("out", out), ("ans", ans)):
        f = Path(td, f"chk_{name}")
        f.write_text(text)
        files.append(str(f))
    return runner.run([config.PYTHON, str(checker)] + files, "", 20).status == "OK"


def bench_checks(d, t, cases, author_outs, td):
    """Problems of tests/bench: reference validator, checker and meta.json. Returns error lines."""
    errs = []
    validator, checker, meta = d / "validator.py", d / "checker.py", d / "meta.json"
    if validator.exists():
        for k, (inp, _) in enumerate(cases, 1):
            r = runner.run([config.PYTHON, str(validator)], inp, 10)
            if r.status != "OK":
                errs.append(f"reference validator rejects sample {k}: {(r.err or r.out).strip()[-160:]}")
    if checker.exists():
        for k, ((inp, out), ans) in enumerate(zip(cases, author_outs), 1):
            if not accepts(checker, inp, ans, ans, td):
                errs.append(f"reference checker rejects the author's output on sample {k}")
            if not accepts(checker, inp, out, ans, td):
                errs.append(f"reference checker rejects the sample output {k}")
            if accepts(checker, inp, "", ans, td):
                errs.append(f"reference checker accepts an empty output on sample {k}")
    if meta.exists():
        m = json.loads(meta.read_text())
        listed, have = set(m.get("solutions", {})), {w.id for w in t.wrong}
        if listed != have:
            errs.append(f"meta.json solutions {sorted(listed)} != files {sorted(have)}")
        for sid, info in m.get("solutions", {}).items():
            if info.get("expected") not in ("WA", "RE", "TL") or not info.get("class"):
                errs.append(f"meta.json {sid}: needs class and expected WA|RE|TL")
    return errs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", default=str(ROOT / "tasks"))
    a = p.parse_args()
    root = Path(a.tasks)
    if not root.is_dir():
        sys.exit(f"no task archive at {root}: unpack it as tasks/<g>/statement.md, <g>-correct.*, <g>-<k>.*")
    errors = 0
    ver = subprocess.run([config.PYTHON, "-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])"],
                         capture_output=True, text=True).stdout.strip()
    print(f"python for solutions: {config.PYTHON} {ver}")
    if ver and tuple(map(int, ver.split("."))) < (3, 11):
        print("  WARNING: Python 3.11+ is needed (solutions may call sys.set_int_max_str_digits); "
              "set HACK_PYTHON to a newer interpreter")
    with tempfile.TemporaryDirectory() as td:
        for t in tasks.load(root):
            cases = samples.extract(t.statement)
            multi = bool(MULTI_RE.search(t.statement))
            print(f"task {t.group}: {len(cases)} samples, {len(t.wrong)} wrong solutions, TL {t.tl} s"
                  + (", several answers allowed" if multi else ""))
            if t.correct is None:
                print("  ERROR: no <g>-correct.* file")
                errors += 1
                continue
            if not cases:
                print("  ERROR: no samples found (expected '### Example' / '### Пример' sections with code blocks)")
                errors += 1
            d = root / t.group
            checker = d / "checker.py" if (d / "checker.py").exists() else None
            bench = (d / "meta.json").exists()
            author_outs = []
            for sol in [t.correct] + t.wrong:
                try:
                    argv = runner.build(sol.source, sol.language, Path(td))
                except Exception as e:
                    print(f"  {sol.id:>10} {sol.language}: ERROR {str(e).splitlines()[0]}")
                    errors += 1
                    continue
                res, why = [], ""
                for k, (inp, out) in enumerate(cases):
                    r = runner.run(argv, inp, max(t.tl * 3, 5))
                    if sol is t.correct:
                        author_outs.append(r.out)
                    if r.status != "OK":
                        res.append(r.status)
                    elif checker and k < len(author_outs):
                        res.append("ok" if accepts(checker, inp, r.out, author_outs[k], td) else "WA")
                    else:
                        res.append("ok" if runner.same_output(r.out, out) else "diff")
                    if r.status == "RE" and not why:
                        why = (r.err.strip().splitlines() or [""])[-1][:160]
                bad = [x for x in res if x not in ("ok", "diff")]
                if sol is not t.correct and not bench:
                    bad = [x for x in bad if x != "WA"]
                author_diff = sol is t.correct and "diff" in res and not multi
                sample_hack = bench and sol is not t.correct and any(x != "ok" for x in res)
                flag = bad or author_diff or sample_hack
                if flag:
                    errors += 1
                print(f"  {sol.id:>10} {sol.language}: {' '.join(res) or '-'}"
                      + ("   <- ERROR" if flag else "") + (f"  ({why})" if why else "")
                      + ("  (a sample breaks this wrong solution)" if sample_hack else ""))
            for e in bench_checks(d, t, cases, author_outs, td):
                print(f"  ERROR: {e}")
                errors += 1
    print("tasks OK" if not errors else f"{errors} problem(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
