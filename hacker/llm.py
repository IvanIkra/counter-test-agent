"""Minimal OpenAI-compatible client for the contest Qwen endpoint."""
import json
import random
import re
import time
import urllib.error
import urllib.request

from . import config
from .log import log_event


def chat(messages, temperature=0.4, max_tokens=4096, tag="", retries=8, timeout=300):
    body = json.dumps({
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }).encode()
    req = urllib.request.Request(
        config.LLM_BASE + "/chat/completions",
        data=body,
        headers={"Authorization": "Bearer " + config.token(), "Content-Type": "application/json"},
    )
    last = None
    attempt = 0
    busy = 0
    while attempt < retries:
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.load(r)
            text = resp["choices"][0]["message"]["content"] or ""
            usage = resp.get("usage", {})
            log_event("llm", tag=tag, secs=round(time.time() - t0, 1),
                      prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"))
            return text
        except urllib.error.HTTPError as e:
            body = e.read()[:300]
            if e.code == 429 and b"insufficient_quota" in body and busy < 200:
                # token quota is a rolling window: wait for it to refill instead of failing the task
                busy += 1
                log_event("llm_quota_wait", tag=tag)
                time.sleep(60)
                continue
            if e.code == 429 and b"concurrency" in body and busy < 200:
                # server-side limit on simultaneous generations: wait, do not burn an attempt
                busy += 1
                time.sleep(2 + random.random() * 3)
                continue
            last = f"HTTP {e.code}: {body.decode('utf-8', 'replace')}"
        except Exception as e:  # network errors, timeouts
            last = repr(e)
        log_event("llm_error", tag=tag, error=last, attempt=attempt)
        attempt += 1
        time.sleep(5 * attempt)
    raise RuntimeError(f"LLM failed: {last}")


def chat_tools(messages, tools, temperature=0.4, max_tokens=4096, tag="", timeout=300):
    """One step of a tool-calling conversation. Returns the assistant message dict."""
    body = json.dumps({"model": config.LLM_MODEL, "messages": messages, "tools": tools,
                       "temperature": temperature, "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(config.LLM_BASE + "/chat/completions", data=body,
                                 headers={"Authorization": "Bearer " + config.token(), "Content-Type": "application/json"})
    for attempt in range(200):
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.load(r)
            usage = resp.get("usage", {})
            log_event("llm", tag=tag, secs=round(time.time() - t0, 1),
                      prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"))
            return resp["choices"][0]["message"]
        except urllib.error.HTTPError as e:
            b = e.read()[:300]
            if e.code == 429:
                if b"insufficient_quota" in b:
                    log_event("llm_quota_wait", tag=tag)
                    time.sleep(60)
                else:
                    time.sleep(2 + random.random() * 3)
                continue
            if attempt >= 3:
                raise RuntimeError(f"LLM HTTP {e.code}: {b!r}")
        except Exception as e:  # flaky TLS / disconnects seen on this server
            if attempt >= 8:
                raise RuntimeError(f"LLM failed: {e!r}")
        time.sleep(5)
    raise RuntimeError("LLM busy")


def ask(prompt, system=None, **kw):
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    return chat(msgs, **kw)


_FENCE = re.compile(r"```[a-zA-Z0-9_+-]*\n(.*?)```", re.S)


def code_blocks(text):
    return [m.group(1) for m in _FENCE.finditer(text)]


def last_python(text):
    """Return the longest fenced code block (models often add small examples)."""
    blocks = code_blocks(text)
    if not blocks:
        # answer cut by max_tokens: take the unterminated block if it compiles
        m = re.search(r"```python\n(.*)$", text, re.S)
        if m:
            try:
                compile(m.group(1), "<llm>", "exec")
                return m.group(1)
            except SyntaxError:
                return None
        return None
    return max(blocks, key=len)


_TEST = re.compile(r"<test>\s*\n?(.*?)</test>", re.S)


def tagged_tests(text):
    out = []
    for m in _TEST.finditer(text):
        t = m.group(1)
        t = re.sub(r"^```[a-z]*\n|```\s*$", "", t.strip("\n"))
        out.append(t.rstrip() + "\n")
    return out
