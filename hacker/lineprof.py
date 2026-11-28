"""Tiny line profiler for Python solutions: python -m hacker.lineprof SOLUTION.py < input.
Prints per-line hit counts and time (approximate, tracing overhead included) to stderr."""
import sys
import time
from collections import defaultdict


def main():
    path = sys.argv[1]
    src = open(path).read()
    code = compile(src, path, "exec")
    hits, cost = defaultdict(int), defaultdict(float)
    state = {"line": None, "t": time.perf_counter()}

    def tracer(frame, event, arg):
        if frame.f_code.co_filename != path:
            return tracer
        if event == "line":
            now = time.perf_counter()
            if state["line"] is not None:
                cost[state["line"]] += now - state["t"]
            state["line"], state["t"] = frame.f_lineno, now
            hits[frame.f_lineno] += 1
        return tracer

    sys.settrace(tracer)
    try:
        exec(code, {"__name__": "__main__"})
    except BaseException as e:  # still report the profile
        print(f"exception: {e!r}"[:200], file=sys.stderr)
    finally:
        sys.settrace(None)
    lines = src.splitlines()
    top = sorted(cost.items(), key=lambda kv: -kv[1])[:8]
    for ln, c in top:
        print(f"line {ln:>3}: {c:7.3f}s  hits {hits[ln]:>8}  | {lines[ln - 1].strip()[:80]}", file=sys.stderr)


if __name__ == "__main__":
    main()
