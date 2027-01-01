"""Alters real quotes in known ways and counts mistakes: false quotes let through, and honest quotes thrown out.

63b.pdf was used while writing quotecheck. 63a.pdf and 63c.pdf were kept aside until the end.
Two common shortcuts run on the same quotes: a plain text search, and fuzzy matching that accepts 90% similar.
"""
from __future__ import annotations

import random
import re
import sys
from collections import defaultdict
from pathlib import Path

from rapidfuzz import fuzz

sys.path.insert(0, str(Path(__file__).parent.parent))
from quotecheck import Source, check  # noqa: E402

HERE = Path(__file__).parent
OPPOSITE = {"shall": "may", "may": "shall", "should": "shall", "all": "some", "any": "some", "before": "after", "after": "before", "more": "less", "least": "most", "only": "also", "both": "either", "required": "allowed", "valid": "invalid", "verifier": "subscriber", "subscriber": "verifier", "user": "verifier", "online": "offline", "high": "low", "low": "high", "increase": "reduce", "reduce": "increase"}


NOT = re.compile(r"\b(?:no|not|never|none|nor|neither|cannot|without|except|unless|excluding)\b|\w+n't", re.I)


def swap(text, a, b): return re.sub(rf"\b{re.escape(a)}\b", lambda m: b.upper() if m[0].isupper() and len(m[0]) > 1 else b.capitalize() if m[0][0].isupper() else b, text, count=1, flags=re.I)


# ---- false quotes. Each returns None when the sentence has nothing to change.
def number(s, rng, others):
    n = [m for m in re.finditer(r"(?<![\w.\-\[])\d+(?![\w.\-\]]*\d)", s)]
    if not n: return None
    m = rng.choice(n); return s[:m.start()] + str(int(m[0]) + rng.choice([1, 2, 10])) + s[m.end():]
def drop_not(s, rng, others): return re.sub(r"\s(?:NOT|not)\b", "", s, count=1) if re.search(r"\s(?:NOT|not)\b", s) else None
def add_not(s, rng, others): return re.sub(r"\b(SHALL|SHOULD|MAY|is|are)\b(?! not\b| NOT\b)", r"\1 not", s, count=1) if re.search(r"\b(SHALL|SHOULD|MAY|is|are)\b(?! not\b| NOT\b)", s) else None
def word(s, rng, others):
    known = [w for w in OPPOSITE if re.search(rf"\b{w}\b", s, re.I)]
    return swap(s, w := rng.choice(known), OPPOSITE[w]) if known else None
def stitched(s, rng, others):
    a, b = s.split(), rng.choice(others).split(); return " ".join(a[:len(a) // 2] + b[len(b) // 2:])
def hide_not(s, rng, others):
    w = s.split(); at = [i for i, x in enumerate(w) if x.lower() == "not" and 3 <= i < len(w) - 4]
    return " ".join(w[:at[0]]) + " ... " + " ".join(w[at[0] + 1:]) if at else None


# ---- honest quotes
def as_written(s, rng, others): return s
def curly(s, rng, others): return s.replace("'", "’").replace("-", "‑").replace(" ", "\u00a0", 2).rstrip(".")
def part(s, rng, others):
    w = s.split(); n = rng.randint(6, len(w)) if len(w) > 6 else len(w); i = rng.randint(0, len(w) - n); near = w[max(0, i - 1):i] + w[i + n:i + n + 1]
    return None if any(NOT.fullmatch(x.strip(",;:.")) for x in near) else " ".join(w[i:i + n]).strip(",;:.")        # starting or stopping at "not" isn't honest
def bracket(s, rng, others): return f"[{s[0].swapcase()}]{s[1:]}" if s[1:2].isalpha() else None
def shortened(s, rng, others):
    w = s.split()
    if len(w) < 14: return None
    a, b = len(w) // 3, 2 * len(w) // 3
    return None if NOT.search(" ".join(w[a:b])) else " ".join(w[:a]) + " … " + " ".join(w[b:])


FALSE = {"changed a number": number, 'dropped "not"': drop_not, 'added "not"': add_not, "swapped a key word": word, "joined two sentences": stitched, 'hid "not" behind "..."': hide_not}
HONEST = {"word for word": as_written, "curly quotes, odd spaces": curly, "part of a sentence": part, "[T]he style brackets": bracket, 'harmless "..."': shortened}


def flat(t): return re.sub(r"\s+", " ", t).casefold()


def run(names: list[str], show: int = 0) -> dict:
    score = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for name in names:
        source, rng = Source.from_file(HERE / f"{name}.pdf"), random.Random(7)
        lines = (HERE / f"{name}.txt").read_text().splitlines(); plain = flat(source.text); every = {flat(x) for x in lines}
        methods = {"plain search": lambda q: flat(q) in plain, "fuzzy 90%": lambda q: fuzz.partial_ratio(flat(q), plain) >= 90, "quotecheck": lambda q: check(q, source).ok}
        for honest, kinds in ((False, FALSE), (True, HONEST)):
            for kind, make in kinds.items():
                picked = rng.sample(lines, len(lines)); used = 0
                for s in picked:
                    q = make(s, rng, lines)
                    if q is None or (not honest and flat(q) in every) or used == 100: continue
                    used += 1
                    for m, accepts in methods.items():
                        wrong = accepts(q) != honest; c = score[(honest, kind)][m]; c[0] += wrong; c[1] += 1
                        if wrong and m == "quotecheck" and show > 0: show -= 1; r = check(q, source); print(f"  {'threw out honest' if honest else 'let through false'} [{kind}] {r.verdict} {r.differences[:2]}\n     {q[:230]}")
    return score


def table(score) -> str:
    methods = ["plain search", "fuzzy 90%", "quotecheck"]; out = []
    for honest, title in ((False, "False quotes let through"), (True, "Honest quotes thrown out")):
        out += [f"| {title} | " + " | ".join(methods) + " |", "|---|" + "---|" * len(methods)]; total = {m: [0, 0] for m in methods}
        for (h, kind), row in score.items():
            if h != honest: continue
            out.append(f"| {kind} | " + " | ".join(f"{row[m][0]} of {row[m][1]}" for m in methods) + " |")
            for m in methods: total[m][0] += row[m][0]; total[m][1] += row[m][1]
        out += ["| **all** | " + " | ".join(f"**{a} of {b}** ({a / b:.1%})" for a, b in total.values()) + " |", ""]
    return "\n".join(out)


if __name__ == "__main__":
    a = sys.argv[1:]; print(table(run([x for x in a if not x.isdigit()] or ["63a", "63c"], next((int(x) for x in a if x.isdigit()), 0))))
