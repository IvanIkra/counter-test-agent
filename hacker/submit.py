"""Submitter: packs found candidates into one ZIP (files at archive root), uploads, tracks results.

State lives in work/state.json: {"confirmed": [...ids], "rejected": {id: [sha1,...]}, "submitted": {sha1: sub_id}}
"""
import hashlib
import json
import threading
import time
import zipfile

from . import api, config
from .log import log_event

STATE = config.WORK / "state.json"
CAND = config.WORK / "candidates"
_lock = threading.Lock()


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"confirmed": [], "rejected": {}, "submitted": {}}


def save_state(s):
    STATE.write_text(json.dumps(s, indent=1))


def _sha(b):
    return hashlib.sha1(b).hexdigest()


def is_hacked(entries):
    """Progress values are "HACKED" once hacked ([] before). Kept permissive for other shapes."""
    if isinstance(entries, str):
        return entries.upper() == "HACKED"
    for e in entries or []:
        if isinstance(e, dict):
            vals = {str(v).lower() for v in e.values()}
            if e.get("success") is True or e.get("hacked") is True or e.get("accepted") is True:
                return True
            if vals & {"hacked", "success", "successful", "accepted", "ok_hack"}:
                return True
        elif e in (True, "hacked", "success"):
            return True
    return False


def sync_progress(state):
    p = api.progress()
    (config.WORK / "progress.json").write_text(json.dumps(p, ensure_ascii=False, indent=1))
    conf = set(state["confirmed"])
    for pid, entries in p.get("results", {}).items():
        if is_hacked(entries):
            conf.add(pid)
    state["confirmed"] = sorted(conf, key=lambda x: tuple(map(int, x.split("-"))))
    return p


def pending_candidates(state):
    out = {}
    if not CAND.exists():
        return out
    for f in CAND.glob("*.in"):
        sid = f.stem
        if sid in state["confirmed"]:
            continue
        data = f.read_bytes()
        h = _sha(data)
        if h in state["rejected"].get(sid, []) or f"{sid}:{h}" in state["submitted"]:
            continue
        out[sid] = (f, data, h)
    return out


def submit_batch(state, on_reject=None):
    cands = pending_candidates(state)
    if not cands:
        return False
    zpath = config.WORK / "outbox" / f"batch_{time.strftime('%H%M%S')}.zip"
    zpath.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for sid, (f, data, h) in sorted(cands.items()):
            z.writestr(f"{sid}.in", data)
    resp = api.submit(zpath)
    sub_id = resp.get("id") or resp.get("submission_id") or (resp.get("submission") or {}).get("id")
    log_event("submitted", ids=sorted(cands), sub_id=sub_id, raw=json.dumps(resp, ensure_ascii=False)[:400])
    for sid, (_, _, h) in cands.items():
        state["submitted"][f"{sid}:{h}"] = sub_id
    save_state(state)
    # wait for judging
    final = None
    for _ in range(60):
        if not sub_id:
            break
        time.sleep(5)
        try:
            st = api.status(sub_id)
        except api.ApiError as e:
            log_event("status_error", error=str(e)[:200])
            continue
        if str(st.get("state", "")).upper() not in ("DONE", "FAILED", "ERROR", "REJECTED"):
            continue
        final = st
        break
    (config.WORK / "outbox" / f"{zpath.stem}.result.json").write_text(json.dumps(final, ensure_ascii=False, indent=1))
    log_event("judged", sub_id=sub_id, raw=json.dumps(final, ensure_ascii=False)[:600])
    sync_progress(state)
    for sid, (f, data, h) in cands.items():
        if sid not in state["confirmed"]:
            state["rejected"].setdefault(sid, []).append(h)
            meta = CAND / f"{sid}.json"
            if meta.exists() and json.loads(meta.read_text()).get("verdict", "").startswith("TL"):
                dfile = config.WORK / "tl_distrust.json"
                d = set(json.loads(dfile.read_text())) if dfile.exists() else set()
                d.add(sid)
                dfile.write_text(json.dumps(sorted(d)))
            log_event("REJECTED", id=sid)
            if on_reject:
                on_reject(sid)
        else:
            log_event("CONFIRMED", id=sid)
    save_state(state)
    return True


def loop(stop_event, on_reject=None, interval=31):
    state = load_state()
    try:
        sync_progress(state)
        save_state(state)
    except Exception as e:
        log_event("progress_error", error=repr(e)[:200])
    last = 0
    while not stop_event.is_set():
        if time.time() - last >= interval:
            try:
                with _lock:
                    if submit_batch(state, on_reject):
                        last = time.time()
            except Exception as e:
                log_event("submit_error", error=repr(e)[:300])
                last = time.time()
        stop_event.wait(3)
