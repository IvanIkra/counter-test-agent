"""Tool-using agent strategy: Qwen drives the search with feedback from real runs.

The harness gives the model tools to run both solutions, validate inputs and stress-test its own
generators. The model sees every observation and picks the next step (ReAct-style loop).
The loop stops when any tool call finds a failing valid input, or after max_steps.
"""
import json

from . import llm, prompts, runner
from .log import log_event

TOOLS = [
    {"type": "function", "function": {
        "name": "try_input",
        "description": "Run the WRONG and the CORRECT solution on a concrete test input. Returns whether the input is "
                       "valid, both outputs (truncated), run times and whether the wrong solution fails.",
        "parameters": {"type": "object", "properties": {"input": {"type": "string", "description": "full test input"}},
                       "required": ["input"]}}},
    {"type": "function", "function": {
        "name": "try_generator",
        "description": "Run a Python 3 program that prints ONE test input (use for large inputs), then judge it like try_input.",
        "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}},
    {"type": "function", "function": {
        "name": "profile",
        "description": "Run the WRONG solution on a Python-generated input under a profiler and return where the time goes "
                       "(total seconds and the most expensive functions/operations). Use it to find what to make slower.",
        "parameters": {"type": "object", "properties": {"code": {"type": "string",
                       "description": "Python 3 program that prints ONE test input"}}, "required": ["code"]}}},
    {"type": "function", "function": {
        "name": "stress",
        "description": "Run a Python 3 random generator (`python gen.py SEED`) for up to `count` seeds and compare the "
                       "WRONG and CORRECT solutions on each input. Returns the first failing input, or statistics.",
        "parameters": {"type": "object", "properties": {"code": {"type": "string"},
                                                        "count": {"type": "integer", "description": "1..500"}},
                       "required": ["code"]}}},
]


def _clip(s, n=400):
    s = s or ""
    return s if len(s) <= n else s[:n] + f"... [{len(s)} chars]"


class Agent:
    def __init__(self, tr, sid, max_steps=12, temperature=0.5):
        self.tr, self.sid, self.max_steps, self.temperature = tr, sid, max_steps, temperature
        self.hit = None

    def _judge(self, inp, how):
        tr, sid = self.tr, self.sid
        if not inp.strip():
            return {"error": "empty input"}
        valid = tr.valid(inp)
        if not valid:
            v = tr.validators[0] if tr.validators else None
            msg = runner.run(v, inp, 10) if v else None
            return {"valid": False, "validator_message": _clip(msg.err or msg.out if msg else "", 300)}
        verdict = tr.judge(sid, inp)
        if verdict:
            self.hit = (inp, verdict, how)
            return {"valid": True, "wrong_solution_fails": True, "verdict": verdict}
        _, argv = tr.wrong[sid]
        w = runner.run(argv, inp, max(tr.t.tl_threshold * 2, 3))
        c = runner.run(tr.correct, inp, 10)
        return {"valid": True, "wrong_solution_fails": False, "wrong_output": _clip(w.out), "correct_output": _clip(c.out),
                "wrong_time_s": round(w.secs, 2), "time_limit_s": tr.t.tl}

    def _tool(self, name, args):
        if name == "try_input":
            return self._judge(args.get("input", ""), "agent:try_input")
        code = args.get("code", "")
        g = self.tr._py(f"agent_{self.sid}.py", code)
        if name == "try_generator":
            r = runner.run(g, "", 30)
            if r.status != "OK":
                return {"generator_error": r.status, "stderr": _clip(r.err, 500)}
            return self._judge(r.out, "agent:try_generator")
        if name == "profile":
            r = runner.run(g, "", 30)
            if r.status != "OK":
                return {"generator_error": r.status, "stderr": _clip(r.err, 500)}
            if not self.tr.valid(r.out):
                return {"valid": False}
            return self._profile(r.out)
        if name == "stress":
            n = max(1, min(int(args.get("count", 200) or 200), 500))
            invalid = errors = 0
            for seed in range(1, n + 1):
                r = runner.run(g, "", 10, args=[str(seed)])
                if r.status != "OK":
                    errors += 1
                    if errors >= 5:
                        return {"generator_error": r.status, "stderr": _clip(r.err, 500)}
                    continue
                if not self.tr.valid(r.out):
                    invalid += 1
                    continue
                v = self.tr.judge(self.sid, r.out)
                if v:
                    self.hit = (r.out, v, "agent:stress")
                    return {"wrong_solution_fails": True, "verdict": v, "seed": seed}
            return {"tests": n, "invalid_inputs": invalid, "generator_errors": errors, "wrong_solution_fails": False}
        return {"error": f"unknown tool {name}"}

    def _profile(self, inp):
        w, argv = self.tr.wrong[self.sid]
        timed = runner.run(argv, inp, max(self.tr.t.tl_threshold * 3, 5))
        out = {"wrong_time_s": round(timed.secs, 2), "time_limit_s": self.tr.t.tl,
               "needed_local_time_s": round(self.tr.t.tl_threshold * 2.5, 2)}
        if w.language.startswith("python"):
            import tempfile
            from . import config
            with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
                f.write(w.source)
            pr = runner.run([config.PYTHON, "-m", "hacker.lineprof", f.name], inp, 120)
            out["line_profile"] = "\n".join(l for l in pr.err.splitlines() if l.startswith(("line", "exception")))
        if self.tr.judge(self.sid, inp):
            self.hit = (inp, self.tr.judge(self.sid, inp), "agent:profile")
            out["wrong_solution_fails"] = True
        return out

    def run(self):
        w, _ = self.tr.wrong[self.sid]
        msgs = [{"role": "system", "content": prompts.SYSTEM},
                {"role": "user", "content": prompts.AGENT.format(statement=self.tr.t.statement, language=w.language,
                                                                 source=w.source, tl=self.tr.t.tl)}]
        for step in range(self.max_steps):
            msg = llm.chat_tools(msgs, TOOLS, temperature=self.temperature, max_tokens=1500, tag=f"{self.sid}:agent")
            calls = msg.get("tool_calls") or []
            msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls} if calls
                        else {"role": "assistant", "content": msg.get("content") or ""})
            if not calls:
                msgs.append({"role": "user", "content": "Continue: call a tool with your next hypothesis."})
                continue
            for call in calls:
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                    obs = self._tool(call["function"]["name"], args)
                except Exception as e:
                    obs = {"error": repr(e)[:300]}
                log_event("agent_step", id=self.sid, step=step, tool=call["function"]["name"],
                          fails=bool(obs.get("wrong_solution_fails")))
                msgs.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": json.dumps(obs)})
                if self.hit:
                    return self.hit
        return None
