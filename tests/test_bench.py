"""Checks for hacker/bench.py on the scoring fixture. Standard library only: uv run python tests/test_bench.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hacker import bench  # noqa: E402

F = ROOT / "tests" / "fixtures" / "scoring"


def test_statuses():
    rows, art = bench.score(F / "problems", F / "run_after")
    got = {r["id"]: (r["status"], r["verdict"]) for r in rows}
    assert got == {"201-1": ("hacked", "WA"), "201-2": ("hacked", "RE"), "201-3": ("no_fail", ""),
                   "201-4": ("invalid", ""), "201-5": ("missed", "")}, got
    by = {r["id"]: r for r in rows}
    assert by["201-1"]["strategy"] == "stress:small" and by["201-1"]["secs"] == 3
    assert by["201-2"]["tokens"] == 1200 and art == {"201": 600}, (by["201-2"], art)


def test_markdown_and_compare():
    before = bench.score(F / "problems", F / "run_before")
    after = bench.score(F / "problems", F / "run_after")
    md = bench.to_markdown(after[0], after[1], F / "run_after", (before[0], before[1], F / "run_before"))
    assert "Hacked: **2/5**" in md, md
    assert "| before | 1 | 0 | 0 | 4 |" in md and "| after | 2 | 1 | 1 | 1 |" in md, md
    assert "| 201-2 | missed | hacked |" in md and "| 201-1 |" not in md.split("Change against")[1], md


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"bench OK: {len(tests)} checks")
