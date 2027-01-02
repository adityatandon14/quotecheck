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
_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER = {w: str(n) for n, w in enumerate(_ONES)} | {t + o: str(n * 10 + i) for n, t in enumerate(_TENS, 2) for i, o in enumerate([""] + _ONES[1:10])}
FRACTION = {"onehalf": "1/2", "onethird": "1/3", "twothirds": "2/3", "onequarter": "1/4", "onefourth": "1/4", "threequarters": "3/4", "threefourths": "3/4"}
_TO_99 = rf"(?:(?:{'|'.join(_TENS)})(?:[-‐‑\s](?:{'|'.join(_ONES[1:10])})(?![^\W\d_]|[-‐‑][^\W\d_]))?|(?:{'|'.join(reversed(_ONES[1:]))}))"
_HUNDREDS = rf"{_TO_99}[-‐‑\s]+hundred(?:(?:[-‐‑\s]+and)?[-‐‑\s]+{_TO_99}(?![^\W\d_])(?!\s+hundred))?"      # one hundred and eighty
# Vowel signs in Hindi and other Indian scripts, and accents stored apart from their letter. \w leaves them out, so "देगा" and "दगा" were the same.
_MARKS = "".join(re.escape(chr(c)) for c in range(0x300, 0x10000) if unicodedata.category(chr(c)) in ("Mn", "Mc"))
_LETTER = rf"[^\W\d_]|[{_MARKS}]"
WORD = re.compile(
    r"(?P<power>[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)"
    rf"|(?P<hundreds>(?<![^\W_])(?i:{_HUNDREDS})(?![^\W\d_]))"
    rf"|(?P<tens>(?<![^\W_])(?i:(?:{'|'.join(_TENS)})[ \t]*[ \t\n][ \t]*(?:{'|'.join(_ONES[1:10])}))(?![^\W\d_]|[-‐‑][^\W\d_]|\s+(?:hundred|thousand|million|lakh|crore)))"      # twenty four
    r"|(?P<point>(?<![\w.])\.\d+)"                            # .5 is 0.5, not 5
    r"|(?P<fraction>(?<![\d/.,])\d{1,2}/\d{1,2}(?![\d/]))"
    r"|(?P<below>(?<![\w)\]])[-−–](?=[$€£¥₹]\s?\d))"        # -$5 isn't $5
    r"|(?P<loss>(?<=[$€£¥₹])\(\d[\d,.]*\))"                  # nor is $(5), the way accounts write a loss
    r"|(?P<number>(?:(?<![\w)\]])[-−–])?\d+(?:[,.]\d+)*(?:\+(?![\w+]|\s*\d))?)"            # aged 18+ isn't aged 18
    r"|(?P<grade>(?<![\w.])[A-Z]{1,3}\+(?![\w+]))"            # a rating of A+ isn't an A
    r"|(?P<minus>(?<![\w.\-])(?:[A-F]|AAA?|BBB?|CCC?)[-−](?=[ \t]+(?![A-Z][a-z])(?!(?:and|or|to)\s+\w+-)|[.,;)\]\"”]|$))"            # nor is a B- a B
    r"|(?P<initials>(?<![\w.])[^\W\d_](?:\.[^\W\d_])+(?![^\W\d_]))"
    rf"|(?P<word>[^\W\d_](?:{_LETTER}|[\u00ad\u200b\u200c\u200d\u2060]|['’](?=[^\W\d_])|[-‐‑\u00ad](?:[ \t]*\n\s*)?(?=[^\W\d_]))*)"
    r"|(?P<about>[~≈](?=\s?[$€£¥₹]?\d))"                      # ~5% isn't 5%
    r"|(?P<sign><=|>=|[%‰$€£¥₹<>=±≤≥≠&])")
FOOTNOTE = re.compile(r"(?<=[^\W\d_⁰¹²³⁴⁵⁶⁷⁸⁹]{4})(?<!metre)(?<!metres)(?<!meter)(?<!meters)(?<!inch)(?<!inches)(?<!feet)(?<!mile)(?<!miles)[⁰¹²³⁴⁵⁶⁷⁸⁹]+$")      # days² is a footnote, km² isn't


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    end: int


MONEY = set("$€£¥₹")
ONE_SIGN = {"percent": "%", "rs": "₹", "inr": "₹", "eur": "€", "gbp": "£", "&": "and", "lakhs": "lakh", "lac": "lakh", "lacs": "lakh", "crores": "crore"}
_MONTHS = "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
ORDINAL_DAY = re.compile(rf"(?:(?<=\d)(?:st|nd|rd|th)(?=,?\s+(?:day\s+)?(?:of\s+)?(?:{_MONTHS})\b)|\b(?:{_MONTHS})\s+\d{{1,2}}(?P<after>st|nd|rd|th)\b)", re.I)      # 31st March is 31 March
QUARTERS = {"1/4": ".25", "1/2": ".5", "3/4": ".75"}
AMOUNT = {"k": "thousand", "m": "million", "mn": "million", "b": "billion", "bn": "billion", "tn": "trillion", "trn": "trillion", "cr": "crore"}      # $5m, ₹20 cr


def _negated(t: str) -> str | None:
    if t == "cannot": return "can"
    if t in ("ain't",) or not t.endswith("n't"): return None
    return {"can't": "can", "won't": "will", "shan't": "shall"}.get(t, t[:-3])


def words(text: str) -> list[Word]:
    out, below, days = [], False, {m.start("after") if m["after"] else m.start() for m in ORDINAL_DAY.finditer(text)}
    for m in WORD.finditer(text):
        t = m[0]
        if m.start() in days: continue
        if m["power"]: t = "^" + t.translate(POWERS)
        elif m["fraction"]: pass
        elif m["below"]: below = True; continue
        elif m["about"]: t = "~"
        elif m["tens"]: t = NUMBER["".join(t.casefold().split())]
        elif m["minus"]: t = t.translate(SAME).casefold()
        elif m["point"]: t = "0" + t
        elif m["hundreds"]:
            n, rest = re.split(r"hundred", re.sub(r"[-‐‑\s]+", "", t.casefold())); rest = re.sub(r"^and", "", rest)
            t = str(int(NUMBER[n]) * 100 + int(NUMBER[rest] if rest else 0))
        elif m["number"] or m["loss"]:
            t = ("-" if m["loss"] or below else "") + t.translate(SAME).strip("()"); below = False
            t = re.sub(r",(?=\d)", "", t) if re.fullmatch(r"-?\d{1,3}(?:,\d{2,3})*,\d{3}(?:\.\d+)?", t) else t      # 12,50 has a decimal comma
            if out and out[-1].text in MONEY: t = re.sub(r"(?<=\d)\.00$", "", t)      # $5,000.00 is $5,000
        else:
            t = unicodedata.normalize("NFKC", FOOTNOTE.sub("", t.translate(DROP))).replace("⁄", "/").translate(SAME).casefold()      # ½ becomes 1/2
            if m["word"]: t = re.sub(r"-\s*", "", t)            # "well-known" and "well-\nknown" and "wellknown" are the same word
            if m["initials"]: t = t.replace(".", "")           # "U.S." and "US"
            if t == "cent" and out and out[-1].text == "per": out[-1] = Word("%", out[-1].start, m.end()); continue
            t = NUMBER.get(t) or FRACTION.get(t) or ONE_SIGN.get(t, t)
            if t in AMOUNT and len(out) > 1 and out[-1].text[-1].isdigit() and out[-2].text in MONEY and not text[out[-1].end:m.start()].strip(): t = AMOUNT[t]
            if verb := _negated(t):                            # "can't", "cannot" and "can not" are all: can, not
                out += [Word(verb, m.start(), m.end()), Word("not", m.start(), m.end())]; continue
        if out and t == out[-1].text and t.isdigit() and text[out[-1].end:m.start()].strip() == "(" and text[out[-1].start:out[-1].end].isdigit() != m[0].isdigit():
            out[-1] = Word(t, out[-1].start, m.end()); continue   # "thirty (30)" is one number, not two
        if t in QUARTERS and out and out[-1].text.isdigit() and text[out[-1].start:out[-1].end].isdigit() and not text[out[-1].end:m.start()].strip(" \u00a0"):
            out[-1] = Word(out[-1].text + QUARTERS[t], out[-1].start, m.end()); continue      # 1½ is 1.5
        out.append(Word(t, m.start(), m.end()))
    return out
