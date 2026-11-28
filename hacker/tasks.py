"""Load tasks from a directory laid out like the organisers' archive:

tasks/<g>/statement.md
tasks/<g>/<g>-correct.(py|cpp)
tasks/<g>/<g>-<k>.(py|cpp)       wrong solutions, id "<g>-<k>"

Limits come from work/problems.json (API listing) when available, else from the statement.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config

LANG = {".py": "python3", ".cpp": "cpp17", ".cc": "cpp17"}


@dataclass
class Solution:
    id: str
    language: str
    source: str


@dataclass
class Task:
    group: str
    statement: str
    correct: Solution
    wrong: list = field(default_factory=list)
    tl: float = 2.0
    tl_threshold: float = 2.0


def _limits():
    f = config.WORK / "problems.json"
    if not f.exists():
        return {}
    data = json.loads(f.read_text())
    return {p["id"]: p for p in data.get("problems", [])}


def _tl_from_statement(text):
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*секунд", text) or re.search(r"(\d+(?:\.\d+)?)\s*s(?:ec|econds?)\b", text)
    return float(m.group(1).replace(",", ".")) if m else None


def load(root: Path):
    limits = _limits()
    tasks = []
    for d in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: int(p.name) if p.name.isdigit() else 10**9):
        g = d.name
        st = (d / "statement.md").read_text()
        correct, wrong = None, []
        for f in sorted(d.iterdir()):
            if f.suffix not in LANG:
                continue
            stem = f.stem
            sol = Solution(stem, LANG[f.suffix], f.read_text())
            if stem.endswith("-correct"):
                correct = sol
            elif re.fullmatch(rf"{re.escape(g)}-\d+", stem):
                wrong.append(sol)
        wrong.sort(key=lambda s: int(s.id.split("-")[1]))
        tl = _tl_from_statement(st) or 2.0
        thr = tl
        if wrong and wrong[0].id in limits:
            lim = limits[wrong[0].id]
            tl = float(lim.get("time_limit_seconds", tl))
            thr = float(lim.get("tl_threshold_seconds", tl))
        tasks.append(Task(g, st, correct, wrong, tl, thr))
    return tasks
