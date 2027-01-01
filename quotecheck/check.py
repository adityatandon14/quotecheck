"""Decides whether a quote is really in the source, and says what's different when it isn't."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .source import Source
from .words import words

FOUND, SHORTENED, CUT, CHANGED, WRONG_PAGE, MISSING, TOO_SHORT = "found", "shortened", "misleading cut", "changed", "wrong page", "not in source", "too short"
GOOD = {FOUND, SHORTENED}
NEGATIVE = set("no not never none neither nor cannot without except unless excluding".split())
STRENGTH = set("shall must should may might can will would could only always all any every some most at least up to if".split()) - {"at", "to", "up"}
GAP = re.compile(r"\[\s*(?:\.\.\.|…)\s*\]|\.\s?\.\s?\.\.?|…|\[[^\]\w]*\]")
MAX_GAP = 80      # words an ellipsis may hide before it stops being the same passage


@dataclass(frozen=True)
class Check:
    quote: str
    verdict: str
    page: int | None = None
    source_text: str = ""
    differences: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool: return self.verdict in GOOD


def negative(w: str) -> bool: return w in NEGATIVE or w.endswith("n't")


def _closest(wanted: list[str], source: Source) -> tuple[int, int, list] | None:
    """The stretch of source that shares the most word pairs with the quote, lined up word by word."""
    places = Counter()
    for size in (3, 2, 1):
        if size > len(wanted): continue
        for i in range(len(wanted) - size + 1):
            at, hits = source.find(wanted[i:i + size]), 0
            while at >= 0 and hits < 200: places[max(0, at - i)] += size; hits += 1; at = source.find(wanted[i:i + size], at + 1)
        if places: break
    best = None
    near = Counter()
    for start, n in places.items():
        for d in range(-4, 5): near[start + d] += n
    for start, _ in near.most_common(12):
        lo = max(0, start - 3); window = [w.text for w in source.words[lo:lo + len(wanted) + 12]]
        m = SequenceMatcher(None, wanted, window, autojunk=False); blocks = [b for b in m.get_matching_blocks() if b.size]
        if not blocks: continue
        same = sum(b.size for b in blocks); first, last = blocks[0].b, blocks[-1].b + blocks[-1].size - 1
        score = same / max(len(wanted), last - first + 1)
        if best is None or score > best[0]:
            first = max(0, first - blocks[0].a); last = min(len(window) - 1, last + len(wanted) - blocks[-1].a - blocks[-1].size)
            best = (score, lo + first, lo + last)
    return (best[1], best[2], best[0]) if best and best[0] >= 0.55 else None


def _cut_at_not(source: Source, first: int, last: int) -> str | None:
    """A quote that starts right after "not", or stops right before it, says the opposite of its sentence."""
    w = source.words
    same_sentence = lambda a, b: not re.search(r"[.;:!?]", source.text[w[a].end:w[b].start])
    if first and negative(w[first - 1].text) and same_sentence(first - 1, first): return f'the word just before the quote is "{w[first - 1].text}"'
    if last + 1 < len(w) and negative(w[last + 1].text) and w[last + 1].text in ("not", "never") and same_sentence(last, last + 1): return f'the word just after the quote is "{w[last + 1].text}"'
    return None


def _condition(source: Source, last: int) -> list[str]:
    """The quote is real, but its sentence carries on with a condition the reader should see."""
    w = source.words
    if last + 1 < len(w) and w[last + 1].text in ("unless", "except", "provided", "if") and not re.search(r"[.;:!?]", source.text[w[last].end:w[last + 1].start]):
        return [f'note: the sentence goes on "{source.original(last + 1, min(last + 6, len(w) - 1))}"']
    return []


def _differences(wanted: list[str], actual: list[str]) -> list[str]:
    out = []
    for tag, a, b, c, d in SequenceMatcher(None, wanted, actual, autojunk=False).get_opcodes():
        if tag == "equal": continue
        q, s = wanted[a:b], actual[c:d]
        kind = ("number" if any(any(ch.isdigit() for ch in w) for w in q + s) else "negative" if any(map(negative, q)) != any(map(negative, s))
                else "strength" if (set(q) ^ set(s)) & STRENGTH else "words")
        said = f'quote says "{" ".join(q)}", source says "{" ".join(s)}"' if q and s else f'quote adds "{" ".join(q)}"' if q else f'quote leaves out "{" ".join(s)}"'
        out.append(f"{kind}: {said}")
    return sorted(out, key=lambda x: ("negative", "number", "strength", "words").index(x.split(":")[0]))


def _pieces(quote: str) -> list[list[str]]:
    quote = re.sub(r"\[(\w)\](?=\w)", r"\1", quote)                     # [T]he becomes The
    return [p for p in ([w.text for w in words(x)] for x in GAP.split(quote)) if p]


def check(quote: str, source: Source, page: int | None = None, least: int = 4) -> Check:
    """`page` is the page the answer claims, if it gives one. `least` is the fewest words that count as evidence."""
    pieces = _pieces(quote)
    if sum(map(len, pieces)) < least: return Check(quote, TOO_SHORT)
    matches, at = [], source.find(pieces[0])
    while at >= 0:
        ends, here = [at + len(pieces[0]) - 1], at
        for p in pieces[1:]:
            nxt = source.find(p, ends[-1] + 1)
            if nxt < 0 or nxt - ends[-1] - 1 > MAX_GAP: here = None; break
            ends += [nxt, nxt + len(p) - 1]
        if here is not None: matches.append((at, ends))
        at = source.find(pieces[0], at + 1)
    if matches:
        on_page = [m for m in matches if page is None or source.page(m[0]) <= page <= source.page(m[1][-1])]
        first, ends = (on_page or matches)[0]; text = source.original(first, ends[-1]); where = source.page(first)
        if not on_page: return Check(quote, WRONG_PAGE, where, text, [f"answer says page {page}, the quote is on page {where}"])
        if edge := _cut_at_not(source, first, ends[-1]): return Check(quote, CUT, where, text, [edge])
        if len(pieces) == 1: return Check(quote, FOUND, where, text, _condition(source, ends[-1]))
        hidden = [w for a, b in zip(ends[::2], ends[1::2]) for w in source.words[a + 1:b]]
        lost = [w.text for w in hidden if negative(w.text)]
        if lost: return Check(quote, CUT, where, text, [f'the part left out contains "{lost[0]}"'])
        return Check(quote, SHORTENED, where, text, _condition(source, ends[-1]))
    wanted = [w for p in pieces for w in p]
    if near := _closest(wanted, source):
        first, last, _ = near
        if diff := _differences(wanted, [w.text for w in source.words[first:last + 1]]):
            return Check(quote, CHANGED, source.page(first), source.original(first, last), diff)
    return Check(quote, MISSING)


# A straight quote opens only when no letter or digit comes before it, so 5" (inches) can't swallow the real quote after it.
QUOTED = re.compile(r"(?:[“«]|(?<!\w)\")([^“”«»\"]{8,}?)[”»\"](?:[^\S\n]*[\(\[,]?[^\S\n]*(?:on\s+|see\s+)?(?:p\.|pp\.|pg\.|page|pages)[^\S\n]*(\d+))?", re.I)


def check_answer(answer: str, source: Source, least: int = 4) -> list[Check]:
    """Checks every quotation in a piece of writing. Shorter ones are skipped: they're names for things, not evidence."""
    found = [(m.start(), m[1], int(m[2]) if m[2] else None) for m in QUOTED.finditer(answer)] + list(_block_quotes(answer))
    return [c for c in (check(q, source, page, least) for _, q, page in sorted(found, key=lambda x: x[0])) if c.verdict != TOO_SHORT]


def _block_quotes(answer: str):
    """Markdown block quotes ("> ..."). Each paragraph is one quote. One that has quote marks in it is left to QUOTED."""
    for block in re.finditer(r"(?:^[ \t]*>[^\n]*(?:\n|\Z))+", answer, re.M):
        lines = [re.sub(r"^[ \t>]+", "", x) for x in block[0].split("\n")]
        lines = ["" if re.match(r"(?:[—–]|--?\s)|\[!", x) else x for x in lines]           # "— Policy, page 3" says who, not what
        for text in re.split(r"\n\s*\n", "\n".join(lines)):
            page = re.search(r"\s*[\(\[]?(?:p\.|pg\.|page)\s*(\d+)[\)\]]?\.?\s*$", text, re.I)
            quote = re.sub(r"[*_]{1,2}(?=\S)|(?<=\S)[*_]{1,2}", "", text[:page.start()] if page else text).strip()
            if quote and not QUOTED.search(text): yield block.start(), quote, int(page[1]) if page else None


def page_number(given) -> int | None:
    """Models write a page as 3, "3" or "p. 3". Anything without a number counts as no page given."""
    m = re.search(r"\d+", str(given)) if given is not None else None
    return int(m[0]) if m else None
