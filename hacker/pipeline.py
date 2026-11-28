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
import hashlib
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


# A checker must reject at least this share of mutated author outputs. Not 100%: in multi-answer
# problems some mutations (two lines swapped, ...) can still be correct answers.
MUTANT_REJECT = 0.75

try:  # pure-function library from #8; the local fallback below keeps the same signature
    from .probes import mutate_output
except ImportError:
    mutate_output = None


try:
    from .probes import extract_bounds
except ImportError:
    extract_bounds = None

_INPUT_HEAD = re.compile(r"^#+\s*(?:input|входные\s+данные|формат\s+входных\s+данных|формат\s+ввода)\b.*$", re.I | re.M)


def _input_section(statement):
    """Text under the input-format heading up to the next heading; the whole statement if there is none."""
    m = _INPUT_HEAD.search(statement)
    if not m:
        return statement
    nxt = re.search(r"^#+\s", statement[m.end():], re.M)
    return statement[m.end():m.end() + nxt.start()] if nxt else statement[m.end():]


def bounds_hint(statement):
    """(prompt text, number of bounds) for the validator prompt; ("", 0) when off or nothing was found.
    Only names that occur in the input section are listed: a bound on the answer is not an input bound."""
    if not config.BOUNDS or extract_bounds is None:
        return "", 0
    try:
        bounds = extract_bounds(statement)
    except Exception:  # a parser bug must not stop the pipeline
        return "", 0
    sec = _input_section(statement)
    lines = []
    for name, (lo, hi) in bounds.items():
        if lo is None and hi is None:
            continue
        base = re.escape(name.split("_")[0])
        if not re.search(r"(?<![A-Za-z\\])" + base + r"(?![A-Za-z])", sec):
            continue
        if lo is not None and hi is not None:
            lines.append(f"- {lo} <= {name} <= {hi}")
        elif lo is not None:
            lines.append(f"- {name} >= {lo}")
        else:
            lines.append(f"- {name} <= {hi}")
    if not lines:
        return "", 0
    return prompts.BOUNDS_HINT.format(lines="\n".join(lines)), len(lines)


def _mutate_output(out, seed=0, n=20):
    """Up to n distinct outputs that differ from `out`: one number +-1 / 0 / -1 / large, two lines
    swapped, last line dropped, a line duplicated, last token dropped. Deterministic for a seed."""
    if mutate_output is not None:
        return mutate_output(out, seed=seed, n=n)
    rnd = random.Random(seed)
    lines = out.rstrip("\n").split("\n")
    toks = [(i, j, t) for i, ln in enumerate(lines) for j, t in enumerate(ln.split())]
    nums = [x for x in toks if re.fullmatch(r"-?\d+(\.\d+)?", x[2])]
    cands = []

    def with_token(i, j, new):
        ls = [ln.split() for ln in lines]
        ls[i][j] = new
        return "\n".join(" ".join(t) for t in ls) + "\n"

    for i, j, t in rnd.sample(nums, min(len(nums), 5)):
        v = float(t) if "." in t else int(t)
        for new in (v + 1, v - 1, 0, -1, 10**9 + 7):
            if new != v:
                cands.append(with_token(i, j, f"{new:.6f}" if isinstance(v, float) else str(new)))
    if len(lines) >= 2:
        a, b = rnd.sample(range(len(lines)), 2)
        ls = lines[:]
        ls[a], ls[b] = ls[b], ls[a]
        cands.append("\n".join(ls) + "\n")
        cands.append("\n".join(lines[:-1]) + "\n")
    if lines:
        k = rnd.randrange(len(lines))
        cands.append("\n".join(lines[:k + 1] + lines[k:]) + "\n")
    if toks:
        ls = [ln.split() for ln in lines]
        last = max(i for i, l in enumerate(ls) if l)
        ls[last] = ls[last][:-1]
        cands.append("\n".join(" ".join(t) for t in ls) + "\n")
    out_toks, res, seen = out.split(), [], set()
    for c in cands:
        if c.split() != out_toks and c.split() and c not in seen:
            seen.add(c)
            res.append(c)
    return res[:n]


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


_speed = None  # (factors on the reference machine, benchmark of this machine)


def judge_speed(language):
    """How many times slower the judge runs `language` than THIS machine (hacker/tlcal.py).
    A local time above threshold * 1.15 / speed counts as TL. The factor is stored for the reference
    machine and rescaled by a short benchmark of this one, measured once per process."""
    global _speed
    from . import tlcal
    with _timing_lock:
        if _speed is None:
            f = config.WORK / "tl_calibration.json"
            ref = dict(tlcal.DEFAULT_SPEED)
            if f.exists():
                ref.update(json.loads(f.read_text()))
            bench = tlcal.measure()
            tlcal.log_bench(bench)
            _speed = (ref, bench)
    ref, bench = _speed
    key = "cpp17" if language.startswith("cpp") else language
    return float(ref.get(key, 1.0)) * tlcal.machine_speed(bench, language)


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
        self.alt_validator = None  # second, independent validator: reconciled, then a second opinion on candidates
        self._lenient = None       # best checker that failed only the mutation test (fallback)
        self._disputes = {}        # sha1 of a candidate the two validators disagree on -> valid (arbiter answer)
        self._dispute_lock = threading.Lock()
        self.oracle_rejects = {}   # sid -> inputs the validator accepted but the author solution failed on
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

    def _new_validator(self, role, tries):
        base = 0.2 if role == "primary" else 0.6
        hint, nbounds = bounds_hint(self.t.statement)
        for i in range(tries):
            code = llm.last_python(ask(prompts.VALIDATOR.format(statement=self.t.statement, bounds=hint),
                                       f"{self.t.group}:validator", min(base + 0.3 * i, 1.0)))
            if not code:
                continue
            v = self._py(f"validator_{self.stamp}_{role}_{i}.py", code)
            ok = all(runner.run(v, s_in, 10).status == "OK" for s_in, _ in self.samples)
            log_event("artifact", group=self.t.group, kind="validator", role=role, attempt=i, accepts_samples=ok,
                      bounds=nbounds)
            if ok:
                return v
        return None

    def build_validator(self, tries=3):
        """Primary validator plus one independent alternative (a single extra attempt).

        Only one validator is ever active: several in self.validators would mean their intersection,
        and an over-strict validator costs hacks while a lax one only costs submissions."""
        with ThreadPoolExecutor(2) as ex:
            fp = ex.submit(self._new_validator, "primary", tries)
            fa = ex.submit(self._new_validator, "alt", 1)
            try:
                alt = fa.result()
            except Exception as e:  # the alternative is optional: a model error must not discard the primary
                log_event("build_error", group=self.t.group, step="validator_alt", error=repr(e)[:300], retry=False)
                alt = None
            primary = fp.result()
        if not primary and not alt:
            log_event("artifact_missing", group=self.t.group, kind="validator")
            return
        self.validators = [primary or alt]
        self.alt_validator = alt if primary else None

    def _arbitrate(self, inp, rejecting):
        """Ask Qwen whether a disputed input is valid. True / False, or None if the answer is unclear."""
        reason = runner.run(rejecting, inp, 10)
        cut = 1500
        text = ask(prompts.VALIDATOR_ARBITER.format(
            reason=(reason.err or reason.out or "(no message)")[-400:], size=len(inp.encode()),
            cut=", first 1500 shown" if len(inp) > cut else "", input=inp[:cut], statement=self.t.statement),
            f"{self.t.group}:validator_arbiter", 0.1, max_tokens=300)
        line = next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "").upper()
        if line.startswith("INVALID") and '"' in line:
            return False  # a quoted explicit constraint is required to call an input invalid
        if line.startswith("VALID") or line.startswith("INVALID"):
            return True
        return None

    def reconcile_validators(self, seeds=6, max_ask=3):
        """Run both validators on samples and generator outputs; settle disagreements by the author
        solution (crash or hang = invalid input, no model call) and then by Qwen with the explicit-only
        rule. The validator that is right more often stays active."""
        alt = self.alt_validator
        if not alt or not self.validators:
            return
        prim = self.validators[0]
        pool, seen = [s for s, _ in self.samples], set()
        for g in self.gens:
            for mode in ("small", "edge", "medium"):
                for seed in range(1, seeds + 1):
                    r = runner.run(g, "", 10, args=[str(seed), mode])
                    if r.status == "OK" and r.out.strip():
                        pool.append(r.out)
        dis = []
        for inp in pool:
            if inp in seen:
                continue
            seen.add(inp)
            a = runner.run(prim, inp, 10).status == "OK"
            b = runner.run(alt, inp, 10).status == "OK"
            if a != b:
                dis.append((inp, a))
        score, oracle, asked = {"primary": 0, "alt": 0}, 0, 0
        for inp, prim_ok in sorted(dis, key=lambda d: len(d[0]))[:2 * max_ask]:  # smallest disputed inputs
            ref = runner.run(self.correct, inp, timeout=max(self.t.tl_threshold * 5, 10))
            if ref.status != "OK":
                valid, oracle = False, oracle + 1
            elif asked < max_ask:
                valid, asked = self._arbitrate(inp, alt if prim_ok else prim), asked + 1
                if valid is None:
                    continue
            else:
                continue
            score["primary" if prim_ok == valid else "alt"] += 1
        chosen = "alt" if score["alt"] > score["primary"] else "primary"
        if chosen == "alt":
            self.validators, self.alt_validator = [alt], prim
        log_event("artifact", group=self.t.group, kind="validator_pair", inputs=len(seen), disagreements=len(dis),
                  oracle_invalid=oracle, asked=asked, score_primary=score["primary"], score_alt=score["alt"],
                  chosen=chosen)

    def _alt_disputes(self, inp, max_calls=5):
        """Second opinion on a candidate. Generator outputs rarely reach the inputs a lax validator lets
        through; candidates of the hacking strategies do. True = the other validator rejects it and the
        arbiter (explicit constraints only) agrees, so the candidate is dropped."""
        alt = self.alt_validator
        if not alt or runner.run(alt, inp, 10).status == "OK":
            return False
        key = hashlib.sha1(inp.encode()).hexdigest()
        with self._dispute_lock:
            if key not in self._disputes:
                if len(self._disputes) >= max_calls:
                    return False  # model budget for disputes spent: trust the active validator
                self._disputes[key] = self._arbitrate(inp, alt) is not False
                log_event("validator_dispute", group=self.t.group, valid=self._disputes[key], bytes=len(inp))
            return not self._disputes[key]

    def _author_fails(self, sid, inp):
        """Author solution as an oracle: if it crashes or hangs, the input is invalid (lax validator)."""
        ref = runner.run(self.correct, inp, timeout=max(self.t.tl_threshold * 5, 10))
        if ref.status == "OK":
            return False
        self.oracle_rejects[sid] = self.oracle_rejects.get(sid, 0) + 1
        return True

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
        self._lenient = None  # (rejected share, checker) of the best checker that failed only the mutation test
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
        if self._lenient:
            # a lenient checker still catches WA on outputs it rejects; no checker would trust no WA at all
            self.checker = self._lenient[1]
            log_event("artifact", group=self.t.group, kind="checker", fallback=True, self_check=True,
                      mutants_rejected_share=round(self._lenient[0], 2))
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

    def _mutation_test(self, c, inputs, per_input=12):
        """Run the checker on mutated author outputs. Returns (rejected share, total, feedback)."""
        total = rejected = 0
        accepted = []
        for k, inp in enumerate(inputs):
            ans = runner.run(self.correct, inp, timeout=max(self.t.tl_threshold * 5, 10)).out
            if not ans.strip():
                continue
            for m in _mutate_output(ans, seed=k, n=per_input):
                total += 1
                if self._check_with(c, inp, m, ans):
                    accepted.append((inp, ans, m))
                else:
                    rejected += 1
        share = rejected / total if total else 1.0
        fb = ""
        if accepted:
            inp, ans, m = accepted[0]
            fb = (f"The checker ACCEPTED {len(accepted)} of {total} outputs made by slightly changing the jury's "
                  f"answer (a number changed, a line swapped, dropped or duplicated, a token removed). "
                  f"Most such outputs are wrong answers. Check this one against the statement: if it is not a "
                  f"correct answer for the input, the checker must reject it.\nInput:\n{inp[:500]}\n"
                  f"Jury's answer:\n{ans[:300]}\nAccepted output:\n{m[:300]}")
        return share, total, fb

    def _try_checker(self, text, i):
        """Self-check a checker; returns (ok, code, feedback)."""
        code = llm.last_python(text)
        if not code:
            return False, None, ""
        # unique file name per run: never overwrite a checker that worked before
        c = self._py(f"checker_{self.stamp}_{i}.py", code)
        good, fb = self._selfcheck_checker(c)
        share, total = None, 0
        if good:
            share, total, mfb = self._mutation_test(c, [s for s, _ in self.samples])
            if share < MUTANT_REJECT:
                good, fb = False, mfb
                if not self._lenient or share > self._lenient[0]:
                    self._lenient = (share, c)
        log_event("artifact", group=self.t.group, kind="checker", unique=False, attempt=i, self_check=good,
                  mutants=total, mutants_rejected_share=None if share is None else round(share, 2))
        if good:
            self.checker = c
        return good, code, fb

    def audit_checker(self, n=5):
        """After the generators exist: mutation test on generated inputs, not only on the samples.
        One repair attempt if the checker is too lenient there; the repair is kept only if it still
        passes the sample self-check and rejects more mutations."""
        if not self.checker or not self.gens:
            return
        inputs = []
        for seed in range(1, 4 * n):
            r = runner.run(self.gens[seed % len(self.gens)], "", 10, args=[str(seed), "small"])
            if r.status == "OK" and r.out.strip() and self.valid(r.out) and r.out not in inputs:
                inputs.append(r.out)
            if len(inputs) >= n:
                break
        share, total, fb = self._mutation_test(self.checker, inputs)
        repaired = False
        if share < MUTANT_REJECT and fb:
            code = llm.last_python(ask(prompts.REPAIR.format(
                what="output checker (usage: python checker.py INPUT_FILE OUTPUT_FILE ANSWER_FILE)",
                statement=self.t.statement, code=Path(self.checker[-1]).read_text(), feedback=fb),
                f"{self.t.group}:checker_repair", 0.3))
            if code:
                c = self._py(f"checker_{self.stamp}_audit.py", code)
                if self._selfcheck_checker(c)[0]:
                    share2, _, _ = self._mutation_test(c, inputs)
                    if share2 > share:
                        self.checker, share, repaired = c, share2, True
        log_event("artifact", group=self.t.group, kind="checker_audit", inputs=len(inputs), mutants=total,
                  mutants_rejected_share=round(share, 2), repaired=repaired)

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
        v = self._judge(sid, inp)
        return None if v and self._alt_disputes(inp) else v

    def _judge(self, sid, inp):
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
            # distrusted: the judge already refused TL candidates of this solution
            need = thr * 2.0 if sid in tl_distrust() else thr * 1.15 / judge_speed(self.wrong[sid][0].language)
            if r.status == "TL" or r.secs > need:
                return None if self._author_fails(sid, inp) else f"TL({r.secs:.2f}s)"
            # The judge machine is usually slower than a laptop: remember the slowest valid input.
            if r.secs > thr * 0.4 and r.secs > self.slowest.get(sid, (0, ""))[0]:
                self.slowest[sid] = (r.secs, inp)
        if r.status == "RE":
            return None if self._author_fails(sid, inp) else "RE"
        ref = runner.run(self.correct, inp, timeout=max(thr * 5, 10))
        if ref.status != "OK":
            self.oracle_rejects[sid] = self.oracle_rejects.get(sid, 0) + 1
            return None  # author solution failed: the input is invalid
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
                hit = any(self._guarded(sid, name, getattr(self, name), sid, temp)
                          for name in ("tle_sweep", "tle", "analyze") if name in only) or \
                    ("agent" in only and self._guarded(sid, "agent", self.agent, sid, temp))
                rnd += 1
                if hit:
                    break
                continue
            if self._guarded(sid, "cross", self.cross, sid):
                break
            if self._guarded(sid, "stress", self.stress, sid, self.gens, 20 if rnd == 0 else 40):
                break
            if self._guarded(sid, "analyze", self.analyze, sid, temp):
                break
            if self._guarded(sid, "targeted", self.targeted, sid, temp, 40):
                break
            if self._guarded(sid, "tle", self.tle, sid, temp):
                break
            # The agent resends its whole dialogue every step: ~4k input tokens per call.
            # It is opt-in because the hourly input quota is shared by the whole team.
            if os.environ.get("HACK_AGENT") == "1" and self._guarded(sid, "agent", self.agent, sid, temp):
                break
            rnd += 1
        if sid not in self.hacked and sid in self.slowest:
            # Budget exhausted without a sure hack: offer the slowest valid input as a long shot.
            secs, inp = self.slowest[sid]

            def offer():
                if not self._author_fails(sid, inp) and not self._alt_disputes(inp):
                    self.found(sid, inp, f"TL?(local {secs:.2f}s)", "slowest")
            self._guarded(sid, "slowest", offer, pause=0)
        log_event("attack_done", id=sid, hacked=sid in self.hacked, rounds=rnd + 1, secs=round(time.time() - start),
                  oracle_rejects=self.oracle_rejects.get(sid, 0))

    def _guarded(self, sid, name, fn, *args, pause=30):
        """Run one strategy; an exception (model unreachable after the client's retries, or a bug, kept
        visible by its repr) costs this round only, not the rest of the solution's budget."""
        try:
            return fn(*args)
        except Exception as e:
            log_event("strategy_error", id=sid, strategy=name, error=repr(e)[:300])
            time.sleep(pause)
            return False

    def _build_step(self, step, fn, done, window):
        """Run an artifact build step. If it raises (model unreachable), wait and retry until `window`
        seconds have passed; `done()` = the step already produced enough before failing.
        True = the step finished, False = it gave up."""
        start = time.time()
        while True:
            try:
                fn()
                return True
            except Exception as e:
                if done():
                    log_event("build_error", group=self.t.group, step=step, error=repr(e)[:300], retry=False)
                    return True
                retry = time.time() - start + 60 < window
                log_event("build_error", group=self.t.group, step=step, error=repr(e)[:300], retry=retry)
                if not retry:
                    return False
                time.sleep(60)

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
            "alt_validator": self.alt_validator, "no_trusted_wa": self.no_trusted_wa}, indent=1))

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
        alt = a.get("alt_validator")
        self.alt_validator = alt if alt and Path(alt[-1]).exists() else None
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
            window = min(self.budget_s, 900)
            with ThreadPoolExecutor(3) as ex:
                fv = ex.submit(self._build_step, "validator", self.build_validator, lambda: bool(self.validators), window)
                fc = ex.submit(self._build_step, "checker", self.build_checker, lambda: False, window)
                ok_v, ok_c = fv.result(), fc.result()
            if not ok_c and not self.checker:
                self.no_trusted_wa = True  # unknown whether answers are unique: do not trust WA without a checker
            ok_g = self._build_step("gen", self.build_generators, lambda: bool(self.gens), window)
            for name, step in (("validator_pair", self.reconcile_validators), ("checker_audit", self.audit_checker)):
                try:
                    step()
                except Exception as e:  # optional checks: keep the artifacts that already exist
                    log_event("build_error", group=self.t.group, step=name, error=repr(e)[:300], retry=False)
            if ok_v and ok_c and ok_g:
                self.save_artifacts()  # a build degraded by model errors is not saved, so a rerun rebuilds it
        todo = [sid for sid in self.wrong if sid not in self.hacked]
        with ThreadPoolExecutor(len(todo) or 1) as ex:
            list(ex.map(self.attack, todo))
