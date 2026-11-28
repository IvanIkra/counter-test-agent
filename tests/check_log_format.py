"""Check that the event log contract in docs/LOG_FORMAT.md matches the code.

Fails when hacker/*.py writes an event that is not documented, or when the sample log
(tests/sample_log.jsonl) is missing an event or uses an undocumented one.
Standard library only: uv run python tests/check_log_format.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "LOG_FORMAT.md"
SAMPLE = ROOT / "tests" / "sample_log.jsonl"


def code_events():
    names = set()
    for f in sorted((ROOT / "hacker").glob("*.py")):
        names |= set(re.findall(r"log_event\(\s*[\"']([A-Za-z_]+)[\"']", f.read_text(encoding="utf-8")))
    return names


def documented_events():
    # event rows of the tables: | `name` | fields | meaning |
    return set(re.findall(r"^\|\s*`([A-Za-z_]+)`\s*\|", DOC.read_text(encoding="utf-8"), re.M))


def sample_events():
    names = set()
    for line in SAMPLE.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue  # the sample ends with a half-written line on purpose
        names.add(rec.get("event") or rec.get("kind"))
    return names


def main():
    code, doc, sample = code_events(), documented_events(), sample_events()
    errors = []
    if not code:
        errors.append("no log_event calls found in hacker/*.py")
    for name in sorted(code - doc):
        errors.append(f"event {name!r} is written by hacker/*.py but missing in docs/LOG_FORMAT.md")
    for name in sorted(code - sample):
        errors.append(f"event {name!r} has no example in tests/sample_log.jsonl")
    for name in sorted(sample - doc):
        errors.append(f"event {name!r} in tests/sample_log.jsonl is not documented")
    for e in errors:
        print("ERROR:", e)
    if errors:
        sys.exit(1)
    print(f"log format OK: {len(code)} events in code, all documented and present in the sample")


if __name__ == "__main__":
    main()
