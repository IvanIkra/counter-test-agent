"""Per-task hacking pipeline.

For each task:
  1. Qwen writes a validator, a checker (only when answers are not unique) and random generators.
     Each artifact is self-checked against the statement samples and the author solution.
  2. For every wrong solution that is not hacked yet, strategies run in rounds:
       stress    - random generators vs the author solution
       analyze   - Qwen reads the wrong code and proposes concrete failing inputs
       targeted  - Qwen writes a generator biased to the suspected bug, then stress
       tle       - Qwen writes a worst-case generator for this code, we time it
  3. A candidate counts only if the validator accepts it and the wrong solution
     crashes / exceeds the time threshold / gives an answer the checker rejects.
     It is saved to work/candidates/<id>.in for the submitter.
"""
import json
import os
import random
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, llm, prompts, runner, samples
from .log import log_event

CAND = config.WORK / "candidates"
_llm_slots = threading.BoundedSemaphore(config.LLM_PARALLEL)
_timing_lock = threading.Lock()
# Statement phrases meaning "several correct outputs are possible" (Russian and English).
MULTI_RE = re.compile(r"любой из них|любую из них|любое из них|выведите любо|выведите люб|если (таких|решений|ответов) несколько|any of them|print any|output any|multiple (possible )?answers", re.I)


# Output tokens are the scarce resource (~500k/hour per team), so answers are capped.
MAX_OUT = 2000


def input_size_limit(statement):
    """Explicit input size limit from the statement ("размер входа не превышает 1 Мб"), in bytes."""
    m = re.search(r"(?:размер[^.\n]{0,40}вход|input[^.\n]{0,40}size)[^.\n]{0,40}?(\d+(?:[.,]\d+)?)\s*(мб|mb|кб|kb|байт|bytes?)",
                  statement, re.I)
    if not m:
        return None
    num = float(m.group(1).replace(",", "."))
    unit = m.group(2).lower()
    mult = 10**6 if unit in ("мб", "mb") else 10**3 if unit in ("кб", "kb") else 1
    return int(num * mult)


def tl_distrust():
    """Solutions whose TL candidates the judge already rejected: the judge is faster than our
    machine for them, so from now on only inputs running over 2x the limit count."""
    f = config.WORK / "tl_distrust.json"
    return set(json.loads(f.read_text())) if f.exists() else set()


def ask(prompt, tag, temperature=0.4, max_tokens=MAX_OUT):
    with _llm_slots:
        return llm.ask(prompt, system=prompts.SYSTEM, tag=tag, temperature=temperature, max_tokens=max_tokens)


class TaskRunner:
    def __init__(self, task, hacked=frozenset(), budget_s=900, wait_confirm=False, reuse=True):
        self.t = task
        self.reuse = reuse
        self.wait_confirm = wait_confirm
        self.slowest = {}  # sid -> (local seconds, input)
        self.dir = config.WORK / "groups" / task.group
        self.dir.mkdir(parents=True, exist_ok=True)
        self.bin = self.dir / "bin"
        self.hacked = set(hacked)
        self.budget_s = budget_s
        self.samples = samples.extract(task.statement)
        self.correct = runner.build(task.correct.source, task.correct.language, self.bin)
        self.wrong = {w.id: (w, runner.build(w.source, w.language, self.bin)) for w in task.wrong}
        self.validators, self.gens, self.checker = [], [], None
        self.no_trusted_wa = False
        self._last_check_err = ""
        self.stamp = time.strftime("%H%M%S")
        self.max_bytes = input_size_limit(task.statement)

    # ---------- artifacts ----------
    def _py(self, name, code):
        f = self.dir / name
        f.write_text(code)
        return [config.PYTHON, str(f)]

    def valid(self, inp):
        if self.max_bytes and len(inp.encode()) > self.max_bytes:
            return False
        if not self.validators:
            return True
        return all(runner.run(v, inp, 10).status == "OK" for v in self.validators)

    def build_validator(self, tries=3):
        for i in range(tries):
            code = llm.last_python(ask(prompts.VALIDATOR.format(statement=self.t.statement), f"{self.t.group}:validator", 0.2 + 0.3 * i))
            if not code:
                continue
            v = self._py(f"validator_{self.stamp}_{i}.py", code)
            ok = all(runner.run(v, s_in, 10).status == "OK" for s_in, _ in self.samples)
            log_event("artifact", group=self.t.group, kind="validator", attempt=i, accepts_samples=ok)
            if ok:
                self.validators = [v]
                return
        log_event("artifact_missing", group=self.t.group, kind="validator")

    def multi_answer_hint(self):
        """Cheap deterministic signals that several outputs can be correct."""
        if MULTI_RE.search(self.t.statement):
            return True
        for s_in, s_out in self.samples:
            r = runner.run(self.correct, s_in, 10)
            if r.status == "OK" and not runner.same_output(r.out, s_out):
                return True
        return False

    def build_checker(self, tries=6):
        forced = self.multi_answer_hint()
        code, fb = None, ""
        for i in range(tries):
            if code and fb:
                prompt = prompts.REPAIR.format(what="output checker (usage: python checker.py INPUT_FILE OUTPUT_FILE ANSWER_FILE)",
                                               statement=self.t.statement, code=code, feedback=fb)
            elif forced:
                prompt = prompts.CHECKER_FORCED.format(statement=self.t.statement)
            else:
                prompt = prompts.CHECKER.format(statement=self.t.statement)
            text = ask(prompt, f"{self.t.group}:checker", 0.2 + 0.2 * i)
            if "UNIQUE" in text.split("```")[0] and "```" not in text:
                if forced:
                    continue
                log_event("artifact", group=self.t.group, kind="checker", unique=True)
                return
            ok, code, fb = self._try_checker(text, i)
            if ok:
                return
        if forced and self._reuse_old_checker():
            return
        log_event("artifact_missing", group=self.t.group, kind="checker", forced=forced)
        if forced:
            self.no_trusted_wa = True  # without a checker WA verdicts cannot be trusted

    def _selfcheck_checker(self, c):
        good, fb = bool(self.samples), ""
        for s_in, s_out in self.samples:
            r = runner.run(self.correct, s_in, 10)
            for label, out in (("the author's (correct) output", r.out), ("the sample answer from the statement", s_out)):
                if not self._check_with(c, s_in, out):
                    good = False
                    fb = fb or f"The checker REJECTED {label}, which is correct.\nInput:\n{s_in[:500]}\nOutput:\n{out[:500]}\n{self._last_check_err[-400:]}"
            if self._check_with(c, s_in, ""):
                good = False
                fb = fb or "The checker ACCEPTED an empty output; it must reject it."
        return good, fb

    def _try_checker(self, text, i):
        """Self-check a checker; returns (ok, code, feedback)."""
        code = llm.last_python(text)
        if not code:
            return False, None, ""
        # unique file name per run: never overwrite a checker that worked before
        c = self._py(f"checker_{self.stamp}_{i}.py", code)
        good, fb = self._selfcheck_checker(c)
        log_event("artifact", group=self.t.group, kind="checker", unique=False, attempt=i, self_check=good)
        if good:
            self.checker = c
        return good, code, fb

    def _reuse_old_checker(self):
        """Fallback: an earlier run may have produced a checker that passes the self-check."""
        for f in sorted(self.dir.glob("checker*.py"), key=lambda p: p.stat().st_mtime, reverse=True):
            if self.stamp in f.name:
                continue
            c = [config.PYTHON, str(f)]
            if self._selfcheck_checker(c)[0]:
                self.checker = c
                log_event("artifact", group=self.t.group, kind="checker", reused=f.name, self_check=True)
                return True
        return False

    def _check_with(self, checker, inp, out, ans=None):
        """testlib-style: checker INPUT OUTPUT ANSWER, ANSWER = author's output on INPUT."""
        if ans is None:
            ans = runner.run(self.correct, inp, 10).out
        with tempfile.TemporaryDirectory() as td:
            fi, fo, fa = Path(td, "in"), Path(td, "out"), Path(td, "ans")
            fi.write_text(inp)
            fo.write_text(out)
            fa.write_text(ans)
            r = runner.run(checker + [str(fi), str(fo), str(fa)], "", 20)
            self._last_check_err = "Checker stderr/stdout:\n" + (r.err or r.out)
            return r.status == "OK"

    def _gen_feedback(self, g):
        """Run a generator on 10 seeds; return (#valid, feedback text about the first failure)."""
        okc, fb = 0, ""
        for seed in range(1, 11):
            r = runner.run(g, "", 10, args=[str(seed), "small"])
            if r.status != "OK" or not r.out.strip():
                fb = fb or f"Generator failed ({r.status}) on `{seed} small`:\n{r.err[-600:]}"
                continue
            bad = [v for v in self.validators if runner.run(v, r.out, 10).status != "OK"]
            if bad:
                vr = runner.run(bad[0], r.out, 10)
                fb = fb or (f"Output of `{seed} small` was rejected by the input validator.\n"
                            f"Output:\n{r.out[:600]}\nValidator message:\n{vr.err[-400:] or vr.out[-400:]}")
                continue
            okc += 1
        return okc, fb

    def build_generators(self, n=2, repairs=2):
        for i in range(n):
            code = llm.last_python(ask(prompts.GENERATOR.format(statement=self.t.statement), f"{self.t.group}:gen", 0.5 + 0.2 * i))
            for rep in range(repairs + 1):
                if not code:
                    break
                g = self._py(f"gen_{self.stamp}_{i}_{rep}.py", code)
                okc, fb = self._gen_feedback(g)
                log_event("artifact", group=self.t.group, kind="gen", attempt=i, repair=rep, valid_of_10=okc)
                if okc >= 5 or rep == repairs:
                    if okc >= 2:  # invalid outputs are filtered later by the validator anyway
                        self.gens.append(g)
                    break
                code = llm.last_python(ask(prompts.REPAIR.format(what="random test generator (usage: python gen.py SEED MODE)",
                                                                  statement=self.t.statement, code=code, feedback=fb),
                                           f"{self.t.group}:gen_repair", 0.3))

    # ---------- judging ----------
    def judge(self, sid, inp):
        """Return verdict string if the wrong solution fails on inp (and inp is valid), else None."""
        if not inp.strip() or len(inp.encode()) > 15 * 1024 * 1024:
            return None
        if not self.valid(inp):
            return None
        _, argv = self.wrong[sid]
        thr = self.t.tl_threshold
        r = runner.run(argv, inp, timeout=max(thr * 2.5, 3))
        if r.status == "TL" or r.secs > thr * 0.4:
            # Timing under parallel load is noisy: re-time this input alone.
            with _timing_lock:
                r = runner.run(argv, inp, timeout=max(thr * 2.5, 3))
            need = thr * 2.0 if sid in tl_distrust() else thr * 1.15
            if r.status == "TL" or r.secs > need:
                return f"TL({r.secs:.2f}s)"
            # The judge machine is usually slower than a laptop: remember the slowest valid input.
            if r.secs > thr * 0.4 and r.secs > self.slowest.get(sid, (0, ""))[0]:
                self.slowest[sid] = (r.secs, inp)
        if r.status == "RE":
            return "RE"
        ref = runner.run(self.correct, inp, timeout=max(thr * 5, 10))
        if ref.status != "OK":
            return None  # author solution failed: input is probably invalid
        if self.checker:
            if self._check_with(self.checker, inp, r.out, ref.out):
                return None
            # guard against a buggy checker: it must accept the author's output on this input
            return "WA" if self._check_with(self.checker, inp, ref.out, ref.out) else None
        if self.no_trusted_wa:
            return None
        return None if runner.same_output(r.out, ref.out) else "WA"

    def found(self, sid, inp, verdict, strategy):
        CAND.mkdir(parents=True, exist_ok=True)
        f = CAND / f"{sid}.in"
        if sid in self.hacked:
            return
        self.hacked.add(sid)
        f.write_text(inp)
        (CAND / f"{sid}.json").write_text(json.dumps({"verdict": verdict, "strategy": strategy,
                                                      "ts": time.strftime("%H:%M:%S"), "bytes": len(inp)}))
        log_event("FOUND", id=sid, verdict=verdict, strategy=strategy, bytes=len(inp))

    # ---------- strategies ----------
    def stress(self, sid, gens, seconds, modes=("small", "edge", "medium"), strategy="stress"):
        end = time.time() + seconds
        seed = random.randint(1, 10**6)
        n = 0
        while time.time() < end and sid not in self.hacked and gens:
            g = gens[n % len(gens)]
            mode = modes[n % len(modes)] if modes else None
            r = runner.run(g, "", 10, args=[str(seed + n)] + ([mode] if mode else []))
            n += 1
            if r.status != "OK":
                continue
            v = self.judge(sid, r.out)
            if v:
                self.found(sid, r.out, v, f"{strategy}:{mode}")
                return True
        log_event("strategy_miss", id=sid, strategy=strategy, tests=n)
        return False

    def analyze(self, sid, temperature):
        w, _ = self.wrong[sid]
        text = ask(prompts.ANALYZE.format(language=w.language, tl=self.t.tl, n=5, statement=self.t.statement,
                                          source=w.source), f"{sid}:analyze", temperature)
        tests = llm.tagged_tests(text)
        code = llm.last_python(text) if "```python" in text else None
        if code:
            r = runner.run(self._py(f"an_{sid}.py", code), "", 20)
            if r.status == "OK":
                tests.append(r.out)
        for t in tests:
            v = self.judge(sid, t)
            if v:
                self.found(sid, t, v, "analyze")
                return True
        log_event("strategy_miss", id=sid, strategy="analyze", tests=len(tests))
        return False

    def targeted(self, sid, temperature, seconds):
        w, _ = self.wrong[sid]
        code = llm.last_python(ask(prompts.TARGETED_GEN.format(language=w.language, statement=self.t.statement,
                                                               source=w.source), f"{sid}:targeted", temperature))
        if not code:
            return False
        g = self._py(f"tg_{sid}.py", code)
        return self.stress(sid, [g], seconds, modes=(), strategy="targeted")

    def input_problem(self, inp):
        """Why an input is invalid (size limit or validator message), or None if it is valid."""
        n = len(inp.encode())
        if self.max_bytes and n > self.max_bytes:
            return f"The input has {n} bytes but the statement limits the input to {self.max_bytes} bytes."
        for v in self.validators:
            r = runner.run(v, inp, 10)
            if r.status != "OK":
                return "The input validator rejected it: " + (r.err or r.out)[-400:]
        return None

    def tle(self, sid, temperature, repairs=2):
        w, _ = self.wrong[sid]
        code = llm.last_python(ask(prompts.TLE_GEN.format(language=w.language, tl=self.t.tl, statement=self.t.statement,
                                                          source=w.source), f"{sid}:tle", temperature))
        for rep in range(repairs + 1):
            if not code:
                log_event("strategy_miss", id=sid, strategy="tle", gen_status="no code in answer")
                return False
            r = runner.run(self._py(f"tle_{sid}_{rep}.py", code), "", 30)
            if r.status != "OK":
                fb = f"The generator failed ({r.status}):\n{r.err[-500:]}"
            else:
                fb = self.input_problem(r.out)
                if fb is None:
                    v = self.judge(sid, r.out)
                    if v:
                        self.found(sid, r.out, v, "tle" if rep == 0 else "tle:repaired")
                        return True
                    break  # valid but not slow enough
            if rep == repairs:
                break
            code = llm.last_python(ask(prompts.REPAIR.format(what="worst-case input generator (prints ONE test)",
                                                              statement=self.t.statement, code=code, feedback=fb),
                                       f"{sid}:tle_repair", 0.3))
        log_event("strategy_miss", id=sid, strategy="tle", gen_status=r.status)
        return False

    def _sweep(self, sid, g):
        _, argv = self.wrong[sid]
        thr = self.t.tl_threshold
        best, biggest = (0.0, None, None), 0
        self._sweep_invalid = None
        for c, z in [(c, z) for c in (1.0, 0.5, 0.1, 0.01) for z in (1.0, 0.3, 0.05, 0.0)]:
            r = runner.run(g, "", 30, args=[str(c), str(z)])
            if r.status != "OK":
                self._sweep_invalid = self._sweep_invalid or f"`{c} {z}`: generator {r.status}: {r.err[-300:]}"
                continue
            problem = self.input_problem(r.out)
            if problem:
                self._sweep_invalid = self._sweep_invalid or f"`{c} {z}` produced an INVALID input: {problem}\nFirst lines:\n{r.out[:200]}"
                continue
            biggest = max(biggest, len(r.out.encode()))
            with _timing_lock:
                t = runner.run(argv, r.out, timeout=max(thr * 3, 5))
            secs = t.secs if t.status != "TL" else thr * 3
            log_event("sweep_point", id=sid, count=c, size=z, secs=round(secs, 2), bytes=len(r.out))
            if secs > best[0]:
                best = (secs, r.out, (c, z))
        return best, biggest

    def tle_sweep(self, sid, temperature, repairs=2):
        """Empirical worst case: Qwen writes a generator parameterised by (count, size) fractions,
        the harness sweeps a grid, times the wrong solution and keeps the slowest valid input.
        If COUNT_FRACTION=1 does not come close to the input-size limit, Qwen gets that feedback."""
        w, _ = self.wrong[sid]
        code = llm.last_python(ask(prompts.TLE_PARAM.format(statement=self.t.statement, language=w.language,
                                                            source=w.source), f"{sid}:tle_sweep", temperature))
        best = (0.0, None, None)
        for rep in range(repairs + 1):
            if not code:
                log_event("strategy_miss", id=sid, strategy="tle_sweep", gen_status="no code in answer")
                return False
            g = self._py(f"sweep_{sid}_{self.stamp}_{rep}.py", code)
            cur, biggest = self._sweep(sid, g)
            if cur[0] > best[0]:
                best = cur
            if best[1] is not None and self.judge(sid, best[1]):
                break
            if rep == repairs:
                break
            if self._sweep_invalid:
                fb = self._sweep_invalid + "\nEvery (COUNT_FRACTION, SIZE_FRACTION) must give a valid input."
            elif self.max_bytes and biggest < 0.5 * self.max_bytes:
                fb = (f"With COUNT_FRACTION=1 the largest input you produced has only {biggest} bytes, but the "
                      f"statement allows up to {self.max_bytes} bytes. COUNT_FRACTION=1 must produce as many "
                      f"elements/queries as fit into the limit (e.g. with SIZE_FRACTION=0 use the shortest values "
                      f"and fill the whole size limit).")
            else:
                fb = f"The slowest input ran {best[0]:.2f}s; the target is {self.t.tl_threshold * 2.5:.1f}s. Make it heavier."
            code = llm.last_python(ask(prompts.REPAIR.format(what="parameterised worst-case generator "
                                                                  "(usage: python gen.py COUNT_FRACTION SIZE_FRACTION)",
                                                             statement=self.t.statement, code=code, feedback=fb),
                                       f"{sid}:tle_sweep_repair", 0.3))
        if best[1] is not None:
            v = self.judge(sid, best[1])
            if v:
                self.found(sid, best[1], v, f"tle_sweep:{best[2]}")
                return True
        log_event("strategy_miss", id=sid, strategy="tle_sweep", best_secs=round(best[0], 2), best_point=best[2])
        return False

    def agent(self, sid, temperature):
        from .agent import Agent
        try:
            hit = Agent(self, sid, max_steps=12, temperature=max(temperature, 0.3)).run()
        except Exception as e:
            log_event("agent_error", id=sid, error=repr(e)[:300])
            return False
        if hit:
            inp, verdict, how = hit
            self.found(sid, inp, verdict, how)
            return True
        log_event("strategy_miss", id=sid, strategy="agent")
        return False

    def cross(self, sid):
        """Zero-cost strategy: wrong solutions of one task often share bugs, so try every input
        already found for sibling solutions (submitted or discarded) against this one."""
        pool = []
        for d in (CAND, config.WORK / "discarded"):
            if d.exists():
                pool += [f for f in d.glob(f"{self.t.group}-*.in") if f.stem != sid]
        for f in pool:
            v = self.judge(sid, f.read_text())
            if v:
                self.found(sid, f.read_text(), v, f"cross:{f.stem}")
                return True
        return False

    def attack(self, sid):
        start = time.time()
        rnd = 0
        while time.time() - start < self.budget_s:
            if sid in self.hacked:
                if not self.wait_confirm or self._confirmed(sid):
                    break
                time.sleep(10)  # submitter will discard sid from self.hacked if the judge rejects it
                continue
            temp = min(0.2 + 0.25 * rnd, 1.0)
            only = set(filter(None, os.environ.get("HACK_ONLY", "").split(",")))
            if only:
                # focused mode: e.g. HACK_ONLY=tle for solutions that can only fail by time
                hit = any(getattr(self, name)(sid, temp) for name in ("tle_sweep", "tle", "analyze") if name in only) or \
                    ("agent" in only and self.agent(sid, temp))
                rnd += 1
                if hit:
                    break
                continue
            if self.cross(sid):
                break
            if self.stress(sid, self.gens, 20 if rnd == 0 else 40):
                break
            if self.analyze(sid, temp):
                break
            if self.targeted(sid, temp, 40):
                break
            if self.tle(sid, temp):
                break
            # The agent resends its whole dialogue every step: ~4k input tokens per call.
            # It is opt-in because the hourly input quota is shared by the whole team.
            if os.environ.get("HACK_AGENT") == "1" and self.agent(sid, temp):
                break
            rnd += 1
        if sid not in self.hacked and sid in self.slowest:
            # Budget exhausted without a sure hack: offer the slowest valid input as a long shot.
            secs, inp = self.slowest[sid]
            self.found(sid, inp, f"TL?(local {secs:.2f}s)", "slowest")
        log_event("attack_done", id=sid, hacked=sid in self.hacked, rounds=rnd + 1, secs=round(time.time() - start))

    def _confirmed(self, sid):
        st = config.WORK / "state.json"
        return st.exists() and sid in json.loads(st.read_text()).get("confirmed", [])

    def _load_reusable(self):
        """Reuse saved artifacts (saves model quota) when they are complete and still on disk."""
        f = self.dir / "artifacts.json"
        if not f.exists():
            return False
        a = json.loads(f.read_text())
        paths = [p[-1] for p in a["validators"] + a["gens"] + ([a["checker"]] if a["checker"] else [])]
        if not a["validators"] or not a["gens"] or not all(Path(p).exists() for p in paths):
            return False
        return self.load_artifacts()

    def save_artifacts(self):
        (self.dir / "artifacts.json").write_text(json.dumps({
            "validators": self.validators, "gens": self.gens, "checker": self.checker,
            "no_trusted_wa": self.no_trusted_wa}, indent=1))

    def load_artifacts(self):
        f = self.dir / "artifacts.json"
        if not f.exists():
            # older runs: take validators that accept all samples; unique-answer tasks only
            if self.multi_answer_hint():
                return False
            for vf in sorted(self.dir.glob("validator*.py")):
                v = [config.PYTHON, str(vf)]
                if all(runner.run(v, s, 10).status == "OK" for s, _ in self.samples):
                    self.validators = [v]
                    break
            return bool(self.validators)
        a = json.loads(f.read_text())
        self.validators, self.gens, self.checker = a["validators"], a["gens"], a["checker"]
        self.no_trusted_wa = a.get("no_trusted_wa", False)
        return True

    def verify_candidates(self):
        """Re-judge saved candidates of this task with the current artifacts; drop the ones that fail."""
        kept = []
        for sid in self.wrong:
            f = CAND / f"{sid}.in"
            if not f.exists():
                continue
            meta = json.loads((CAND / f"{sid}.json").read_text()) if (CAND / f"{sid}.json").exists() else {}
            v = self.judge(sid, f.read_text())
            if v or meta.get("strategy") == "slowest":
                kept.append(sid)
                log_event("verify_ok", id=sid, verdict=v or meta.get("verdict"))
            else:
                (config.WORK / "discarded").mkdir(exist_ok=True)
                f.rename(config.WORK / "discarded" / f.name)
                log_event("verify_drop", id=sid, old=meta.get("verdict"))
        return kept

    def run(self):
        for s_in, s_out in self.samples:
            r = runner.run(self.correct, s_in, 10)
            if not runner.same_output(r.out, s_out):
                log_event("warn", group=self.t.group, msg="author solution differs from sample (multi-answer?)")
        if self.reuse and self._load_reusable():
            log_event("artifacts_reused", group=self.t.group, gens=len(self.gens), checker=bool(self.checker))
        else:
            with ThreadPoolExecutor(3) as ex:
                fv = ex.submit(self.build_validator)
                fc = ex.submit(self.build_checker)
                fv.result()
                fc.result()
            self.build_generators()
            self.save_artifacts()
        todo = [sid for sid in self.wrong if sid not in self.hacked]
        with ThreadPoolExecutor(len(todo) or 1) as ex:
            list(ex.map(self.attack, todo))
