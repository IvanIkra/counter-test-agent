"""Compile and run solutions / generators / validators with time limits."""
import hashlib
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import config


@dataclass
class Result:
    status: str  # OK | RE | TL | CE
    out: str
    err: str
    secs: float


def _hash(s):
    return hashlib.sha1(s.encode()).hexdigest()[:12]


def build(source: str, language: str, cache_dir: Path):
    """Return argv to run the program. C++ is compiled once and cached by hash."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    if language.startswith("python"):
        f = cache_dir / f"{_hash(source)}.py"
        if not f.exists():
            f.write_text(source)
        return [config.PYTHON, str(f)]
    if language.startswith("cpp") or language.startswith("c++"):
        h = _hash(source)
        exe = cache_dir / f"{h}.bin"
        if not exe.exists():
            src = cache_dir / f"{h}.cpp"
            src.write_text(source)
            std = "-std=c++17"
            m = re.search(r"(\d+)", language)
            if m and m.group(1) in ("11", "14", "17", "20", "23"):
                std = f"-std=c++{m.group(1)}"
            errors = []
            for cc in config.cxx_candidates():
                r = subprocess.run(cc + [std, "-O2", "-o", str(exe), str(src)], capture_output=True, text=True)
                if r.returncode == 0:
                    break
                errors.append(r.stderr[-800:])
            else:
                raise RuntimeError("compile error:\n" + "\n---\n".join(errors))
        return [str(exe)]
    raise ValueError(f"unknown language {language}")


def run(argv, inp: str, timeout: float, args=()):
    t0 = time.time()
    try:
        p = subprocess.run(list(argv) + list(args), input=inp.encode(), capture_output=True,
                           timeout=timeout, env={**os.environ, "PYTHONHASHSEED": "0", "PYTHONINTMAXSTRDIGITS": "0"})
    except subprocess.TimeoutExpired as e:
        return Result("TL", (e.stdout or b"").decode("utf-8", "replace"), "", time.time() - t0)
    secs = time.time() - t0
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")[-1500:]
    return Result("OK" if p.returncode == 0 else "RE", out, err, secs)


def _num(tok):
    try:
        return float(tok)
    except ValueError:
        return None


def same_output(a: str, b: str, eps=1e-6) -> bool:
    """Token-wise comparison; numbers containing '.' compared with absolute/relative eps."""
    ta, tb = a.split(), b.split()
    if len(ta) != len(tb):
        return False
    for x, y in zip(ta, tb):
        if x == y:
            continue
        if "." in x or "." in y:
            fx, fy = _num(x), _num(y)
            if fx is not None and fy is not None and abs(fx - fy) <= eps * max(1.0, abs(fy)):
                continue
        if x.lower() == y.lower() and x.lower() in ("yes", "no"):
            continue
        return False
    return True
