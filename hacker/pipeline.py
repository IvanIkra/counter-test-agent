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
import random
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, llm, prompts, runner, samples
from .log import log_event

CAND = config.WORK / "candidates"
_llm_slots = threading.BoundedSemaphore(config.LLM_PARALLEL)


def ask(prompt, tag, temperature=0.4, max_tokens=4096):
    with _llm_slots:
        return llm.ask(prompt, system=prompts.SYSTEM, tag=tag, temperature=temperature, max_tokens=max_tokens)


class TaskRunner:
    def __init__(self, task, hacked=frozenset(), budget_s=900, wait_confirm=False):
        self.t = task
        self.wait_confirm = wait_confirm
        self.slowest = {}  # sid -> (local seconds, input)
        self.slow_tried = set()
        self.dir = config.WORK / "groups" / task.group
        self.dir.mkdir(parents=True, exist_ok=True)
        self.bin = self.dir / "bin"
        self.hacked = set(hacked)
        self.budget_s = budget_s
        self.samples = samples.extract(task.statement)
        self.correct = runner.build(task.correct.source, task.correct.language, self.bin)
        self.wrong = {w.id: (w, runner.build(w.source, w.language, self.bin)) for w in task.wrong}
        self.validators, self.gens, self.checker = [], [], None

    # ---------- artifacts ----------
    def _py(self, name, code):
        f = self.dir / name
        f.write_text(code)
        return [config.PYTHON, str(f)]

    def valid(self, inp):
        if not self.validators:
            return True
        return all(runner.run(v, inp, 10).status == "OK" for v in self.validators)

    def build_validator(self, tries=3):
        for i in range(tries):
            code = llm.last_python(ask(prompts.VALIDATOR.format(statement=self.t.statement), f"{self.t.group}:validator", 0.2 + 0.3 * i))
            if not code:
                continue
            v = self._py(f"validator{i}.py", code)
            ok = all(runner.run(v, s_in, 10).status == "OK" for s_in, _ in self.samples)
            log_event("artifact", group=self.t.group, kind="validator", attempt=i, accepts_samples=ok)
            if ok:
                self.validators = [v]
                return
        log_event("artifact_missing", group=self.t.group, kind="validator")

    def build_checker(self):
        prompt = prompts.CHECKER.format(statement=self.t.statement)
        text = ask(prompt, f"{self.t.group}:checker", 0.2)
        if "UNIQUE" in text.split("```")[0] and "```" not in text:
            log_event("artifact", group=self.t.group, kind="checker", unique=True)
            return
        code = llm.last_python(text)
        if not code:
            return
        c = self._py("checker.py", code)
        # self-check: author output on each sample must be accepted, sample answer too
        good = True
        for s_in, s_out in self.samples:
            r = runner.run(self.correct, s_in, 10)
            if not (self._check_with(c, s_in, r.out) and self._check_with(c, s_in, s_out)):
                good = False
        log_event("artifact", group=self.t.group, kind="checker", unique=False, self_check=good)
        if good:
            self.checker = c

    def _check_with(self, checker, inp, out):
        with tempfile.TemporaryDirectory() as td:
            fi, fo = Path(td, "in"), Path(td, "out")
            fi.write_text(inp)
            fo.write_text(out)
            return runner.run(checker + [str(fi), str(fo)], "", 20).status == "OK"

    def build_generators(self, n=2):
        for i in range(n):
            code = llm.last_python(ask(prompts.GENERATOR.format(statement=self.t.statement), f"{self.t.group}:gen", 0.5 + 0.2 * i))
            if not code:
                continue
            g = self._py(f"gen{i}.py", code)
            okc = 0
            for seed in range(1, 11):
                r = runner.run(g, "", 10, args=[str(seed), "small"])
                if r.status == "OK" and r.out.strip() and self.valid(r.out):
                    okc += 1
            log_event("artifact", group=self.t.group, kind="gen", attempt=i, valid_of_10=okc)
            if okc >= 5:
                self.gens.append(g)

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
        if r.status == "TL" or r.secs > thr * 1.15:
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
            return None if self._check_with(self.checker, inp, r.out) else "WA"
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

    def tle(self, sid, temperature):
        w, _ = self.wrong[sid]
        code = llm.last_python(ask(prompts.TLE_GEN.format(language=w.language, tl=self.t.tl, statement=self.t.statement,
                                                          source=w.source), f"{sid}:tle", temperature))
        if not code:
            return False
        r = runner.run(self._py(f"tle_{sid}.py", code), "", 30)
        if r.status == "OK":
            v = self.judge(sid, r.out)
            if v:
                self.found(sid, r.out, v, "tle")
                return True
        log_event("strategy_miss", id=sid, strategy="tle", gen_status=r.status)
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
            if self.stress(sid, self.gens, 20 if rnd == 0 else 40):
                break
            if self.analyze(sid, temp):
                break
            if self.targeted(sid, temp, 40):
                break
            if self.tle(sid, temp):
                break
            rnd += 1
            if rnd >= 1 and sid in self.slowest and sid not in self.slow_tried:
                secs, inp = self.slowest[sid]
                self.slow_tried.add(sid)
                self.found(sid, inp, f"TL?(local {secs:.2f}s)", "slowest")
        log_event("attack_done", id=sid, hacked=sid in self.hacked, rounds=rnd + 1, secs=round(time.time() - start))

    def _confirmed(self, sid):
        st = config.WORK / "state.json"
        return st.exists() and sid in json.loads(st.read_text()).get("confirmed", [])

    def run(self):
        for s_in, s_out in self.samples:
            r = runner.run(self.correct, s_in, 10)
            if not runner.same_output(r.out, s_out):
                log_event("warn", group=self.t.group, msg="author solution differs from sample (multi-answer?)")
        with ThreadPoolExecutor(3) as ex:
            fv = ex.submit(self.build_validator)
            fc = ex.submit(self.build_checker)
            fv.result()
            fc.result()
        self.build_generators()
        todo = [sid for sid in self.wrong if sid not in self.hacked]
        with ThreadPoolExecutor(len(todo) or 1) as ex:
            list(ex.map(self.attack, todo))
