"""Checks for hacker/report.py on made-up logs. Standard library only: uv run python tests/test_report.py"""
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hacker import report  # noqa: E402

SAMPLE = ROOT / "tests" / "sample_log.jsonl"


def by_strategy(data):
    out = {}
    for h in data["hacks"].values():
        out[h["base"]] = out.get(h["base"], 0) + 1
    return out


def test_sample_without_state():
    data = report.build(SAMPLE, None)
    assert data["confirmed"] == {"1-1", "1-2", "1-3", "2-1", "2-2"}, data["confirmed"]
    assert by_strategy(data) == {"stress": 2, "analyze": 1, "cross": 1, "tle_sweep": 1}, by_strategy(data)
    # 1-3 was rejected once (targeted) and confirmed later (tle_sweep): the later submission counts
    assert data["hacks"]["1-3"]["strategy"].startswith("tle_sweep")
    assert data["broken"] == 1
    md = report.to_markdown(data, SAMPLE)
    assert "Not hacked (seen in the log): 2-3" in md
    assert "| **total** | 5 | 100% |" in md


def test_state_is_authority():
    with tempfile.TemporaryDirectory() as td:
        st = Path(td, "state.json")
        st.write_text(json.dumps({"confirmed": ["1-1", "2-1"], "rejected": {}, "submitted": {}}))
        data = report.build(SAMPLE, st)
        assert data["confirmed_source"] == "state"
        assert set(data["hacks"]) == {"1-1", "2-1"}


def test_broken_and_legacy_lines():
    with tempfile.TemporaryDirectory() as td:
        log = Path(td, "log.jsonl")
        log.write_text("\n".join([
            '{"ts": "2026-01-10 10:00:00", "kind": "llm", "tag": "1:gen", "prompt_tokens": null}',
            '[1, 2]', '"text"', '{"no_event": 1}', '{"ts": "bad", "event": "FOUND", "id": "1-1", "strategy": "stress:small"}',
            '{"ts": "2026-01-10 10:00:05", "event": "CONFIRMED", "id": "1-1"}', '{"ts": "2026-01-10 10:',
        ]) + "\n")
        data = report.build(log, None)
        assert data["broken"] == 4, data["broken"]
        assert data["hacks"]["1-1"]["base"] == "stress"
        report.to_markdown(data, log)  # must not crash on missing times or null tokens


def test_passport_attribution():
    """With an outbox next to log.jsonl the strategy comes from the hack passport (exact bytes)."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        shutil.copy(SAMPLE, work / "log.jsonl")
        outbox = work / "outbox"
        outbox.mkdir()
        z = outbox / "batch_100800.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("2-1.in", "x" * 21)
        (outbox / "batch_100800.result.json").write_text(json.dumps({"results": {"2-1": "HACKED"}, "state": "DONE"}))
        day = report.dt.datetime(2026, 1, 10, 12, 0).timestamp()
        os.utime(z, (day, day))
        data = report.build(work / "log.jsonl", None)
        assert data["hacks"]["2-1"]["source"] == "passport", data["hacks"]["2-1"]
        assert data["hacks"]["2-1"]["strategy"] == "analyze"
        assert data["hacks"]["1-1"]["source"] == "log"


def test_saved_passport_attribution():
    """Shared archives carry passport.json instead of outbox/: it is used for attribution too."""
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        shutil.copy(SAMPLE, work / "log.jsonl")
        (work / "passport.json").write_text(json.dumps({"hacks": [{"id": "1-2", "strategy": "stress:edge"}]}))
        data = report.build(work / "log.jsonl", None)
        assert data["hacks"]["1-2"]["source"] == "passport"
        assert data["hacks"]["1-1"]["source"] == "log"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"report OK: {len(tests)} checks")
