"""Clean-checkout check: compile every solution in a task archive and run it on the statement samples.

No model or contest server calls. Standard library only:
    python3 tests/check_tasks.py                 # tasks/ of the repo
    python3 tests/check_tasks.py --tasks DIR     # e.g. tests/fixtures/problems (made-up problem, used by CI)
Exit code 1 if a solution does not compile or crashes, or the author's solution disagrees with a
sample on a problem whose statement does not allow several answers.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hacker import config, runner, samples, tasks  # noqa: E402
from hacker.pipeline import MULTI_RE  # noqa: E402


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
            for sol in [t.correct] + t.wrong:
                try:
                    argv = runner.build(sol.source, sol.language, Path(td))
                except Exception as e:
                    print(f"  {sol.id:>10} {sol.language}: ERROR {str(e).splitlines()[0]}")
                    errors += 1
                    continue
                res, why = [], ""
                for inp, out in cases:
                    r = runner.run(argv, inp, max(t.tl * 3, 5))
                    res.append(r.status if r.status != "OK" else ("ok" if runner.same_output(r.out, out) else "diff"))
                    if r.status == "RE" and not why:
                        why = (r.err.strip().splitlines() or [""])[-1][:160]
                bad = [x for x in res if x not in ("ok", "diff")]
                author_diff = sol is t.correct and "diff" in res and not multi
                if bad or author_diff:
                    errors += 1
                print(f"  {sol.id:>10} {sol.language}: {' '.join(res) or '-'}"
                      + ("   <- ERROR" if bad or author_diff else "") + (f"  ({why})" if why else ""))
    print("tasks OK" if not errors else f"{errors} problem(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
