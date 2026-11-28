"""Download problem list and every solution source into work/problems/<id>.json (cached)."""
import json
import time

from . import api, config
from .log import log_event


def problem_dir():
    d = config.WORK / "problems"
    d.mkdir(parents=True, exist_ok=True)
    return d


def fetch_all(force=False):
    listing = api.problems()
    (config.WORK / "problems.json").write_text(json.dumps(listing, ensure_ascii=False, indent=1))
    out = []
    for p in listing["problems"]:
        f = problem_dir() / f"{p['id']}.json"
        if f.exists() and not force:
            cached = json.loads(f.read_text())
            if cached.get("version") == p.get("version") and "source" in cached:
                out.append(cached)
                continue
        for attempt in range(8):
            try:
                full = api.problem(p["id"])
                if "source" not in full:
                    raise api.ApiError(0, json.dumps(full)[:200])
                break
            except api.ApiError as e:
                log_event("fetch_retry", id=p["id"], error=str(e)[:200])
                time.sleep(3 * (attempt + 1))
        else:
            raise SystemExit(f"cannot fetch {p['id']}")
        f.write_text(json.dumps(full, ensure_ascii=False, indent=1))
        out.append(full)
    log_event("fetched", count=len(out))
    return out


def load_all():
    files = sorted(problem_dir().glob("*.json"))
    return [json.loads(f.read_text()) for f in files]


def groups(problems):
    g = {}
    for p in problems:
        g.setdefault(p["group"], []).append(p)
    for v in g.values():
        v.sort(key=lambda p: int(p["id"].split("-")[1]))
    return dict(sorted(g.items(), key=lambda kv: int(kv[0])))
