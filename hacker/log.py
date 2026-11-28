"""Append-only JSONL experiment log (work/log.jsonl). Used for the defense write-up."""
import json
import threading
import time

from . import config

_lock = threading.Lock()


def log_event(event, **fields):
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event, **fields}
    config.WORK.mkdir(parents=True, exist_ok=True)
    with _lock, open(config.WORK / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if event not in ("llm",):
        short = {k: v for k, v in fields.items() if not isinstance(v, str) or len(v) < 120}
        print(f"[{rec['ts'][11:]}] {event} {short}", flush=True)
