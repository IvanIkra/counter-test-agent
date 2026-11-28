"""Contest API wrapper (same endpoints as the official client.py)."""
import json
import time
import urllib.error
import urllib.request
import uuid

from . import config


class ApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status = status
        self.body = body


def _call(path, data=None, headers=None, timeout=60):
    h = {"Authorization": "Bearer " + config.token()}
    h.update(headers or {})
    req = urllib.request.Request(config.SERVER + "/api/v1" + path, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise ApiError(e.code, body) from None


def problems():
    return _call("/problems")


def problem(pid):
    return _call("/problems/" + pid)


def progress():
    return _call("/progress")


def status(sub_id):
    return _call("/submissions/" + sub_id)


def submit(zip_path, retries=6):
    """Upload a ZIP; retries 429/5xx with the same idempotency key."""
    key = str(uuid.uuid4())
    data = open(zip_path, "rb").read()
    delay = 31
    for attempt in range(retries):
        try:
            return _call("/submissions", data=data, headers={
                "Content-Type": "application/octet-stream",
                "X-Filename": zip_path.name if hasattr(zip_path, "name") else str(zip_path),
                "Idempotency-Key": key,
            })
        except ApiError as e:
            if e.status in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                time.sleep(delay)
                continue
            raise
