"""Pure helpers for artifact self-checks: no model calls, standard library only.

extract_bounds(statement)  explicit numeric constraints written in a statement
mutate_output(out, seed)   perturbed copies of an output, for testing that a checker rejects them

The operator wires these into the validator and checker self-checks (hacker/pipeline.py).
Signatures are fixed by the issue; change them only after agreeing there.
"""
import random
import re

_OPS = ("<=", ">=", "<", ">")
_IDENT = re.compile(r"[A-Za-z](?:_[A-Za-z0-9]+)?'?$")
# a prose word: 2+ letters, or any Cyrillic word (variables are Latin, usually one letter)
_PROSE = r"(?:[^\W\d_]{2,}|[А-Яа-яЁё]+)"


# ---------- bounds ----------

def _normalise(text):
    """LaTeX / Unicode comparison syntax -> ASCII operators and plain arithmetic."""
    t = text
    t = re.sub(r"\\(?:leqslant|leq|le)(?![A-Za-z])", "<=", t)
    t = re.sub(r"\\(?:geqslant|geq|ge)(?![A-Za-z])", ">=", t)
    t = re.sub(r"\\(?:neq|ne)(?![A-Za-z])", "!=", t)
    t = re.sub(r"\\lt(?![A-Za-z])", "<", t)
    t = re.sub(r"\\gt(?![A-Za-z])", ">", t)
    t = t.replace("≤", "<=").replace("⩽", "<=").replace("≥", ">=").replace("⩾", ">=").replace("≠", "!=")
    t = re.sub(r"\\(?:cdot|times)(?![A-Za-z])", "*", t).replace("·", "*").replace("×", "*")
    t = re.sub(r"\\(?:ldots|dots|cdots)(?![A-Za-z])", "...", t).replace("…", "...")
    t = re.sub(r"\\(?:left|right|mathit|mathrm|text|mathbf)(?![A-Za-z])", "", t)
    t = re.sub(r"(?<=\d)(?:\\,|\\ | | |\xa0)(?=\d{3})", "", t)  # 1\,000 -> 1000
    t = re.sub(r"\\[,;:! ]|~", " ", t)
    t = re.sub(r"_\{([^{}]*)\}", lambda m: "_" + re.sub(r"[\s,]", "", m.group(1)), t)  # a_{i} -> a_i
    t = t.replace("−", "-").replace("–", "-")
    return t


def _segments(statement):
    """Candidate constraint texts: every $...$ math span, plus Unicode/ASCII inequality runs outside math."""
    out = []
    math = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$|\\\((.+?)\\\)", re.S)
    plain = math.sub("\n", statement)
    for m in math.finditer(statement):
        out.append(next(g for g in m.groups() if g is not None))
    run = re.compile(r"[-\w{}^*·.,|()' ]+(?:(?:<=|>=|≤|≥|⩽|⩾|<|>)[-\w{}^*·.,|()' ]+)+")
    for line in plain.splitlines():
        if any(c in line for c in "≤≥⩽⩾") or re.search(r"\w\s*(?:<=|>=)\s*\w", line):
            out += [m.group(0) for m in run.finditer(line)]
    return out


class _Parser:
    """expr := term (('+'|'-') term)* ; term := factor ('*' factor)* ; factor := '-' factor | base ('^' factor)?"""

    def __init__(self, s):
        self.toks = re.findall(r"\d+(?:\.\d+)?|[A-Za-z](?:_[A-Za-z0-9]+)?'?|[-+*^(){}]|\S", s)
        self.i = 0
        self.symbolic = False

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self):
        self.i += 1
        return self.toks[self.i - 1]

    def expr(self):
        v = self.term()
        while self.peek() in ("+", "-"):
            op, w = self.take(), self.term()
            v = None if v is None or w is None else (v + w if op == "+" else v - w)
        return v

    def term(self):
        v = self.factor()
        while self.peek() == "*":
            self.take()
            w = self.factor()
            v = None if v is None or w is None else v * w
        return v

    def factor(self):
        if self.peek() == "-":
            self.take()
            v = self.factor()
            return None if v is None else -v
        v = self.base()
        if self.peek() == "^":
            self.take()
            e = self.factor()
            if v is None or e is None:
                return None
            v = v ** e if e >= 0 or isinstance(v, float) else float(v) ** e
        return v

    def base(self):
        t = self.peek()
        if t is None:
            raise ValueError("unexpected end")
        if t in ("(", "{"):
            self.take()
            v = self.expr()
            if self.peek() not in (")", "}"):
                raise ValueError("unbalanced")
            self.take()
            return v
        if re.fullmatch(r"\d+(?:\.\d+)?", t):
            self.take()
            return float(t) if "." in t else int(t)
        if re.fullmatch(r"[A-Za-z](?:_[A-Za-z0-9]+)?'?", t):
            self.take()
            self.symbolic = True
            return None
        raise ValueError(f"bad token {t!r}")


def _value(text):
    """Number, or a compact symbolic string ("N", "n-1", "2*k"), or raise ValueError."""
    p = _Parser(text)
    if not p.toks:
        raise ValueError("empty")
    v = p.expr()
    if p.peek() is not None:
        raise ValueError("trailing tokens")
    if p.symbolic:
        return re.sub(r"\s+", "", text).replace("{", "(").replace("}", ")")
    if isinstance(v, float) and v.is_integer() and abs(v) < 2**53:
        return int(v)
    return v


def _variables(text):
    """'x, y' -> ['x', 'y']; 'a_1, a_2, ..., a_n' -> ['a_i']; '|a_i|' -> ['|a_i|']; else None."""
    items = [x.strip() for x in text.split(",")]
    if not items or any(not x for x in items):
        return None
    names = []
    for x in items:
        if x == "...":
            continue
        bare = x[1:-1].strip() if x.startswith("|") and x.endswith("|") else x
        if not _IDENT.match(bare):
            return None
        names.append(x if bare is x else f"|{bare}|")
    if "..." in items:  # a_1, a_2, ..., a_n  ->  a_i
        bases = {n.strip("|").split("_")[0] for n in names}
        if len(bases) == 1 and all("_" in n for n in names):
            return [names[0].replace(names[0].strip("|"), bases.pop() + "_i")]
    return names or None


def _strip_words(text, side):
    """Drop prose words (2+ letters, not followed by a subscript) at the start or end of a run."""
    words = text.split()
    word = re.compile(_PROSE + "$")
    if side == "left":
        while words and word.match(words[0]):
            words.pop(0)
    else:
        while words and word.match(words[-1]):
            words.pop()
    return " ".join(words)


def _split_constraints(seg):
    """Split one math span at commas that separate independent constraints (not variable lists)."""
    pieces, cur = [], ""
    for part in seg.split(","):
        if cur:
            before = re.findall(r"\S+", cur)[-1:] or [""]
            after = re.findall(r"\S+", part)[:1] or [""]
            joinable = lambda t: bool(_IDENT.match(t.strip("|"))) or t == "..."
            if joinable(before[0]) and joinable(after[0]):
                cur += "," + part
                continue
            pieces.append(cur)
        cur = part
    if cur:
        pieces.append(cur)
    return pieces


def _unwrap(text):
    """'(1 <= N' / 'N <= 10^6)' -> drop parentheses that do not balance inside the piece."""
    t = text.strip()
    while t.startswith("(") and t.count("(") > t.count(")"):
        t = t[1:].strip()
    while t.endswith(")") and t.count(")") > t.count("("):
        t = t[:-1].strip()
    return t


def _chain(text, out):
    parts = re.split(r"(<=|>=|<|>)", text)
    if len(parts) < 3:
        return
    exprs, ops = [_unwrap(e) for e in parts[0::2]], parts[1::2]
    exprs[0], exprs[-1] = _strip_words(exprs[0], "left"), _strip_words(exprs[-1], "right")
    if len({op[0] for op in ops}) != 1:  # mixed directions: not a bound chain
        return
    if ops[0][0] == ">":  # hi >= x >= lo  ->  lo <= x <= hi
        exprs, ops = exprs[::-1], [("<=" if op == ">=" else "<") for op in ops[::-1]]
    # In lo <= x <= hi only the inner elements are constrained; in a two-element chain the left side
    # ("x <= 10", "a_i <= N"), unless only the right one is a variable ("10^5 >= n" was reversed above).
    inner = range(1, len(exprs) - 1) if len(exprs) > 2 else ([0] if _variables(exprs[0]) else [1])
    for k in inner:
        names = _variables(exprs[k])
        if not names:
            continue
        lo = hi = None
        try:
            if k > 0:
                lo = _value(exprs[k - 1])
                if ops[k - 1] == "<":
                    lo = lo + 1 if isinstance(lo, int) else f"{lo}+1"
            if k + 1 < len(exprs):
                hi = _value(exprs[k + 1])
                if ops[k] == "<":
                    hi = hi - 1 if isinstance(hi, int) else f"{hi}-1"
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
        for name in names:
            if name.startswith("|"):  # |a_i| <= X  ->  -X <= a_i <= X
                name = name.strip("|")
                if isinstance(hi, (int, float)):
                    lo = -hi
            old = out.get(name, (None, None))
            out[name] = (old[0] if old[0] is not None else lo, old[1] if old[1] is not None else hi)


_VAR_MATH = r"\$\s*([A-Za-z](?:_\{?[A-Za-z0-9]+\}?)?)\s*\$"
_WORD_UPPER = r"(?:не\s+превосход\w*|не\s+превыша\w*|не\s+более|не\s+больше|does\s+not\s+exceed|do\s+not\s+exceed|at\s+most|no\s+more\s+than)"
_WORD_LOWER = r"(?:не\s+менее|не\s+меньше|at\s+least|no\s+less\s+than)"
_NUM_TEXT = r"(?:\$([^$]+)\$|(-?\d+(?:[.,]\d+)?))"
_POSITIVE = r"(?:натуральн\w*|целое\s+положительное|положительн\w*\s+цел\w*|positive\s+integers?)"
_NONNEG = r"(?:неотрицательн\w*\s+цел\w*|целое\s+неотрицательное|non-?negative\s+integers?)"


def _word_bounds(statement, out):
    """'$K$, не превосходящее 100', '$n$ does not exceed $10^5$', 'positive integer $n$'."""
    def put(name, lo, hi):
        name = re.sub(r"_\{([^{}]*)\}", r"_\1", name)
        old = out.get(name, (None, None))
        out[name] = (old[0] if old[0] is not None else lo, old[1] if old[1] is not None else hi)

    for words, side in ((_WORD_UPPER, 1), (_WORD_LOWER, 0)):
        for m in re.finditer(_VAR_MATH + r"[^$.;\n]{0,40}?" + words + r"\s*" + _NUM_TEXT, statement, re.I):
            try:
                v = _value(_normalise(m.group(2) or m.group(3).replace(",", ".")).strip())
            except (ValueError, OverflowError):
                continue
            put(m.group(1), *((None, v) if side else (v, None)))
    for words, lo in ((_POSITIVE, 1), (_NONNEG, 0)):
        for m in re.finditer(words + r"\s+(?:(?:чис\w*|numbers?)\s+)?" + _VAR_MATH, statement, re.I):
            put(m.group(1), lo, None)


_OUTPUT_HEAD = re.compile(r"^#+\s*(?:output|выходные\s+данные|формат\s+выходных\s+данных|формат\s+вывода)\b.*$",
                          re.I | re.M)


def _drop_output_section(statement):
    """Constraints on the answer (indices to print, the answer range) are not input constraints."""
    m = _OUTPUT_HEAD.search(statement)
    if not m:
        return statement
    nxt = re.search(r"^#+\s", statement[m.end():], re.M)
    return statement[:m.start()] + (statement[m.end() + nxt.start():] if nxt else "")


def extract_bounds(statement: str) -> dict[str, tuple[object, object]]:
    """Explicit numeric constraints from a statement.
    "$1 \\le N \\le 1000$"            -> {"N": (1, 1000)}
    "$1 \\le a_i \\le 10^9$"          -> {"a_i": (1, 10**9)}
    "$2 \\cdot 10^5$", "$-10^{18}$"   -> parsed as numbers
    "$1 \\le a_i \\le N$"             -> {"a_i": (1, "N")}   (symbolic bound kept as a string)
    "$0 \\le x, y \\le 100$"          -> {"x": (0, 100), "y": (0, 100)}
    Only constraints written in the statement; nothing inferred from the story.
    A missing side is None; a strict bound on an integer is tightened by one ("$p < a$" -> "a-1")."""
    out = {}
    statement = _drop_output_section(statement)
    for seg in _segments(statement):
        # prose words ("and", "и", "где") separate independent constraints in plain text
        for part in re.split(r"!=|(?<!\S)" + _PROSE + r"(?!\S)|[.;:](?=\s|$)", _normalise(seg)):
            for piece in _split_constraints(part):
                if any(op in piece for op in _OPS):
                    _chain(piece, out)
    _word_bounds(statement, out)
    return out


# ---------- output mutations ----------

_NUM = re.compile(r"-?\d+(?:\.\d+)?$")
_FLIP = {"YES": "NO", "NO": "YES", "Yes": "No", "No": "Yes", "yes": "no", "no": "yes",
         "TRUE": "FALSE", "FALSE": "TRUE", "True": "False", "False": "True"}


def _bump(tok, rng):
    if "." in tok:
        return f"{float(tok) + rng.choice((-1, 1)):.{len(tok.split('.')[1])}f}"
    return str(int(tok) + rng.choice((-1, 1)))


def mutate_output(out: str, seed: int = 0, n: int = 20) -> list[str]:
    """Up to n distinct outputs, all different from `out`, deterministic for a seed:
    one number +-1, a number replaced by 0 / -1 / a large value, two lines swapped,
    last line dropped, a line duplicated, tokens truncated, empty output.
    "Different" means a different token sequence, so whitespace-only changes are never returned."""
    rng = random.Random(seed)
    lines = out.rstrip("\n").split("\n") if out.strip() else []
    toks = [(li, ti, t) for li, line in enumerate(lines) for ti, t in enumerate(line.split())]
    nums = [x for x in toks if _NUM.match(x[2])]
    words = [x for x in toks if x[2] in _FLIP]
    base = out.split()

    def render(ls):
        return "\n".join(ls) + "\n" if ls else ""

    def with_token(li, ti, new):
        ls = list(lines)
        parts = ls[li].split()
        parts[ti] = new
        ls[li] = " ".join(parts)
        return render(ls)

    def one(kind):
        if kind == "bump" and nums:
            li, ti, t = rng.choice(nums)
            return with_token(li, ti, _bump(t, rng))
        if kind == "replace" and nums:
            li, ti, t = rng.choice(nums)
            return with_token(li, ti, rng.choice(("0", "-1", str(10**18), str(2**31))))
        if kind == "flip" and words:
            li, ti, t = rng.choice(words)
            return with_token(li, ti, _FLIP[t])
        if kind == "swap" and len(lines) >= 2:
            i, j = rng.sample(range(len(lines)), 2)
            ls = list(lines)
            ls[i], ls[j] = ls[j], ls[i]
            return render(ls)
        if kind == "drop_last" and lines:
            return render(lines[:-1])
        if kind == "duplicate" and lines:
            i = rng.randrange(len(lines))
            return render(lines[: i + 1] + [lines[i]] + lines[i + 1:])
        if kind == "truncate" and toks:
            keep = rng.randrange(len(toks))
            ls, left = [], keep
            for line in lines:
                parts = line.split()
                if left <= 0:
                    break
                ls.append(" ".join(parts[:left]))
                left -= len(parts)
            return render(ls)
        if kind == "empty":
            return ""
        return None

    kinds = ["bump", "replace", "swap", "drop_last", "duplicate", "truncate", "flip", "empty"]
    result, seen = [], {tuple(base)}
    for attempt in range(n * 20):
        if len(result) >= n:
            break
        cand = one(kinds[attempt % len(kinds)])
        if cand is None or tuple(cand.split()) in seen:
            continue
        seen.add(tuple(cand.split()))
        result.append(cand)
    return result
