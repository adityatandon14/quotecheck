"""Turns text into a list of words that compare equal when a person would call them the same.

Layout is ignored: line breaks, hyphens at line ends, ligatures, curly quotes, capitals, commas in big numbers.
Meaning isn't: digits, minus signs, percent signs, currency, powers and comparisons all stay.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

POWERS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
DROP = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))
SAME = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-", "≤": "<=", "≥": ">="})
WORD = re.compile(
    r"(?P<power>[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)"
    r"|(?P<number>(?:(?<![\w)\]])[-−–])?\d+(?:[,.]\d+)*)"
    r"|(?P<initials>(?<![\w.])[^\W\d_](?:\.[^\W\d_])+(?![^\W\d_]))"
    r"|(?P<word>[^\W\d_](?:[^\W\d_]|[\u00ad\u200b]|['’](?=[^\W\d_])|[-‐‑\u00ad](?:[ \t]*\n\s*)?(?=[^\W\d_]))*)"
    r"|(?P<sign><=|>=|[%‰$€£¥₹<>=±≤≥≠])")


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    end: int


ONE_SIGN = {"percent": "%", "rs": "₹", "inr": "₹"}


def _negated(t: str) -> str | None:
    if t == "cannot": return "can"
    if t in ("ain't",) or not t.endswith("n't"): return None
    return {"can't": "can", "won't": "will", "shan't": "shall"}.get(t, t[:-3])


def words(text: str) -> list[Word]:
    out = []
    for m in WORD.finditer(text):
        t = m[0]
        if m["power"]: t = "^" + t.translate(POWERS)
        elif m["number"]:
            t = t.translate(SAME); t = re.sub(r",(?=\d)", "", t) if re.fullmatch(r"-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?", t) else t
        else:
            t = unicodedata.normalize("NFKC", t.translate(DROP)).translate(SAME).casefold()
            if m["word"]: t = re.sub(r"-\s*", "", t)            # "well-known" and "well-\nknown" and "wellknown" are the same word
            if m["initials"]: t = t.replace(".", "")           # "U.S." and "US"
            if t == "cent" and out and out[-1].text == "per": out[-1] = Word("%", out[-1].start, m.end()); continue
            t = ONE_SIGN.get(t, t)
            if verb := _negated(t):                            # "can't", "cannot" and "can not" are all: can, not
                out += [Word(verb, m.start(), m.end()), Word("not", m.start(), m.end())]; continue
        out.append(Word(t, m.start(), m.end()))
    return out
