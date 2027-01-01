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
NEGATIVE = set("no not never none neither nor cannot without except unless excluding nothing nobody nowhere hardly rarely seldom barely scarcely".split())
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
    same_sentence = lambda a, b, ends=".;:!?": not re.search(f"[{ends}]", source.text[w[a].end:w[b].start])
    if first and negative(w[first - 1].text) and same_sentence(first - 1, first, ".;!?" if w[first - 1].text in ("not", "never") else ".;:!?"): return f'the word just before the quote is "{w[first - 1].text}"'
    lead = _list_start(source, first)
    if lead is not None and w[lead].text in ("not", "never"): return f'the list it comes from starts "{source.original(max(0, lead - 3), lead)}"'
    if last + 1 < len(w) and w[last + 1].text in ("not", "never") and same_sentence(last, last + 1, ".;:!?,"): return f'the word just after the quote is "{w[last + 1].text}"'
    return None


def _list_start(source: Source, first: int) -> int | None:
    """For a quote that starts at a list item, the last word before the list: "not" in "The insurer shall not: (a) ... (b) ..."."""
    kind = lambda t: "1" if t.isdigit() else "i" if set(t) <= set("ivx") else "a"
    w = source.words
    if first - 1 not in source.labels: return None
    want = kind(w[first - 1].text)
    for i in range(first - 1, max(0, first - 400), -1):
        if i in source.labels and w[i].text == want and ":" in source.text[w[i - 1].end:w[i].start]: return i - 1
    return None


def _condition(source: Source, first: int, last: int) -> list[str]:
    """The quote is real, but its sentence says something more that the reader should see."""
    w = source.words
    lead = _list_start(source, first)
    if lead is not None:
        begin = lead
        while begin and lead - begin < 15 and not re.search(r"[.;:!?]", source.text[w[begin - 1].end:w[begin].start]): begin -= 1
        if any(negative(x.text) for x in w[begin:lead + 1]): return [f'note: the list it comes from starts "{source.original(begin, lead)}"']
    if last + 1 < len(w) and w[last + 1].text in ("not", "never") and "," in source.text[w[last].end:w[last + 1].start]:
        return [f'note: the sentence goes on "{source.original(last + 1, min(last + 6, len(w) - 1))}"']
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


def _only_labels_left_out(wanted: list[str], actual: list[str], first: int, source: Source) -> bool:
    """True when the quote is the source word for word, apart from list labels such as (a)."""
    return [w for i, w in enumerate(actual, first) if i not in source.labels] == wanted


def _wrong_page(pages: tuple, where: int) -> str:
    return f"answer says page {pages[0] if pages[0] == pages[1] else f'{pages[0]}-{pages[1]}'}, the quote is on page {where}"


def _pieces(quote: str) -> list[list[str]]:
    quote = re.sub(r"\[(\w)\](?=\w)", r"\1", quote)                     # [T]he becomes The
    return [p for p in ([w.text for w in words(x)] for x in GAP.split(quote)) if p]


def check(quote: str, source: Source, page: int | str | tuple[int, int] | None = None, least: int = 4) -> Check:
    """`page` is the page the answer claims, if it gives one: 3, "p. 3", "3-4" or (3, 4). `least` is the fewest words that count as evidence."""
    page = page if isinstance(page, tuple) else page_number(page)
    pieces, pages = _pieces(quote), page if isinstance(page, tuple) else (page, page)
    on = lambda first, last: page is None or source.page(first) <= pages[1] and pages[0] <= source.page(last)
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
        on_page = [m for m in matches if on(m[0], m[1][-1])]
        first, ends = (on_page or matches)[0]; text = source.original(first, ends[-1]); where = source.page(first)
        if not on_page: return Check(quote, WRONG_PAGE, where, text, [_wrong_page(pages, where)])
        if edge := _cut_at_not(source, first, ends[-1]): return Check(quote, CUT, where, text, [edge])
        if len(pieces) == 1: return Check(quote, FOUND, where, text, _condition(source, first, ends[-1]))
        hidden = [w for a, b in zip(ends[::2], ends[1::2]) for w in source.words[a + 1:b]]
        lost = [w.text for w in hidden if negative(w.text)]
        if lost: return Check(quote, CUT, where, text, [f'the part left out contains "{lost[0]}"'])
        return Check(quote, SHORTENED, where, text, _condition(source, first, ends[-1]))
    wanted = [w for p in pieces for w in p]
    if near := _closest(wanted, source):
        first, last, _ = near
        actual = [w.text for w in source.words[first:last + 1]]
        if _only_labels_left_out(wanted, actual, first, source):
            text, where = source.original(first, last), source.page(first)
            if not on(first, last): return Check(quote, WRONG_PAGE, where, text, [_wrong_page(pages, where)])
            if edge := _cut_at_not(source, first, last): return Check(quote, CUT, where, text, [edge])
            return Check(quote, FOUND, where, text, _condition(source, first, last))
        if diff := _differences(wanted, actual):
            return Check(quote, CHANGED, source.page(first), source.original(first, last), diff)
    return Check(quote, MISSING)


# A straight quote opens only when no letter or digit comes before it, so 5" (inches) can't swallow the real quote after it.
PAGES = r"(?:p\.|pp\.|pg\.|pages?)\s*(?P<page>\d+(?:\s*(?:[-–—]|and|&)\s*\d+)?)"
AFTER = rf"(?:[^\S\n]*[\(\[,]?[^\S\n]*(?:on\s+|see\s+)?{PAGES})?"
QUOTED = re.compile(rf"(?:[“«]|(?<!\w)\")(?P<text>[^“”«»\"]{{8,}}?)[”»\"]{AFTER}", re.I)
SINGLE = re.compile(rf"(?:‘|(?<!\w)')(?=\S)(?P<text>(?:[^'‘’\n]|(?<=\w)['’](?=\w)){{8,}}?)['’](?!\w){AFTER}", re.I)      # the ' in "insurer's" doesn't end it


def _quotations(text: str) -> list[re.Match]:
    double = list(QUOTED.finditer(text))
    return double + [m for m in SINGLE.finditer(text) if not any(m.start() < d.end() and d.start() < m.end() for d in double)]


def check_answer(answer: str, source: Source, least: int = 4) -> list[Check]:
    """Checks every quotation in a piece of writing. Shorter ones are skipped: they're names for things, not evidence."""
    found = [(m.start(), m["text"], page_number(m["page"])) for m in _quotations(answer)] + list(_block_quotes(answer, least))
    return [c for c in (check(q, source, page, least) for _, q, page in sorted(found, key=lambda x: x[0])) if c.verdict != TOO_SHORT]


def _block_quotes(answer: str, least: int):
    """Markdown block quotes ("> ..."). Each paragraph is one quote. One with a quotation inside it is left to _quotations."""
    for block in re.finditer(r"(?:^[ \t]*>[^\n]*(?:\n|\Z))+", answer, re.M):
        lines = [re.sub(r"^[ \t>]+", "", x) for x in block[0].split("\n")]
        lines = ["" if re.match(r"(?:[—–]|--?\s)|\[!", x) else x for x in lines]           # "— Policy, page 3" says who, not what
        for text in re.split(r"\n\s*\n", "\n".join(lines)):
            page = re.search(rf"\s*[\(\[]?{PAGES}[\)\]]?\.?\s*$", text, re.I)
            quote = re.sub(r"[*_]{1,2}(?=\S)|(?<=\S)[*_]{1,2}", "", text[:page.start()] if page else text).strip()
            inside = any(len(words(m["text"])) >= least for m in _quotations(text))      # shorter ones are defined terms, like "Insured Person"
            if quote and not inside: yield block.start(), quote, page_number(page["page"]) if page else None


def page_number(given) -> int | tuple[int, int] | None:
    """Models write a page as 3, "3", "p. 3" or "3-4". Anything without a number counts as no page given."""
    m = re.search(r"(\d+)(?:\s*(?:[-–—]|and|&)\s*(\d+))?", str(given)) if given is not None else None
    if not m: return None
    first, last = int(m[1]), int(m[2] or m[1])
    return (first, last) if first < last <= first + 20 else first
