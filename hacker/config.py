"""Runtime configuration. Everything can be overridden with environment variables."""
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("HACK_WORK", ROOT / "work"))


def _load_dotenv():
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if v.strip():
            os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

SERVER = os.environ.get("HACK_SERVER", "https://hack-contest.hse-hack-club.ru").rstrip("/")
LLM_BASE = os.environ.get("LLM_BASE", SERVER + "/v1").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "Qwen/Qwen3-Coder-Next")
LLM_PARALLEL = int(os.environ.get("LLM_PARALLEL", "4"))


def token() -> str:
    t = os.environ.get("HACK_TOKEN")
    if t:
        return t.strip()
    f = Path(os.environ.get("HACK_TOKEN_FILE", ROOT / ".secrets/participant.token"))
    if f.exists():
        return f.read_text().strip()
    raise SystemExit("No team key: put it into .secrets/participant.token or set HACK_TOKEN")


def cxx_candidates():
    """Compilers to try in order. CXX overrides. clang gets a <bits/stdc++.h> shim."""
    if os.environ.get("CXX"):
        return [[os.environ["CXX"]]]
    out = []
    for name in ("g++-15", "g++-14", "g++-13", "g++-12", "g++", "clang++"):
        path = shutil.which(name)
        if path:
            flags = [path, "-I", str(Path(__file__).parent / "include")]
            if "clang" in name:
                flags.append("-Wno-c++11-narrowing")  # gcc accepts narrowing in braces, clang does not
            out.append(flags)
    if not out:
        raise SystemExit("No C++ compiler found")
    return out


PYTHON = os.environ.get("HACK_PYTHON", "python3")
# Numeric bounds from the statement as a hint in the validator prompt; 0 = off (before/after runs).
BOUNDS = os.environ.get("HACK_BOUNDS", "1") != "0"
