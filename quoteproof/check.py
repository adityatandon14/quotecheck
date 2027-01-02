"""Decides whether a quote is really in the source, and says what's different when it isn't."""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal
from difflib import SequenceMatcher
from html import unescape

from .source import IN_WORD, Source
from .words import _ONES, MONEY, NUMBER, words

FOUND, SHORTENED, CUT, CHANGED, WRONG_PAGE, MISSING, TOO_SHORT = "found", "shortened", "misleading cut", "changed", "wrong page", "not in source", "too short"
GOOD = {FOUND, SHORTENED}
NEGATIVE = set("no not never non none neither nor cannot without except unless excluding nothing nobody nowhere hardly rarely seldom barely scarcely".split())
# Verbs that turn the sentence round without a "not": "is prohibited from sharing", "excludes loss by negligence".
TURNS = re.compile(r"(?:exclud|exempt|prohibit|forbid|refus|declin|den(?:y|ies|ied)$|prevent|bann?(?:ed|s)?$|bar(?:red|s)$|loses?$|false$|untrue$|waive|unable$|ineligib|fail(?:s|ed)?$|reject|avoid(?:s|ed)?$|refrain|stop$|ceas(?:e|es|ed)$|stop(?:s|ped)$|void$|illegal$|unlawful$|acquit|lack(?:s|ed)?$|forg(?:et|ets|ot|otten)$|neglect(?:s|ed)?$)")
STRENGTH = set("shall must should may might can will would could only always all any every some most at least up to if".split()) - {"at", "to", "up"}
LIMITS = {"unless", "except", "provided", "if", "only", "subject", "until", "but", "excluding", "however", "although", "though"}
GOES_ON = LIMITS | {"less", "minus", "once", "when", "where", "after", "within", "before", "while", "without", "solely", "exclusively", "insofar", "assuming", "whenever", "till", "during", "whichever", "barring", "upon", "pending", "otherwise"}      # only a limit when it comes straight after the quote      # the sentence goes on to say when it holds
LIMIT_PAIRS = {("save", "as"), ("at", "its"), ("for", "up"), ("to", "a"), ("for", "a"), ("other", "than"), ("apart", "from"), ("save", "for"), ("save", "where"), ("save", "that"), ("up", "to"), ("or", "else"), ("as", "long"), ("so", "long"), ("so", "far"),
               ("or", "above"), ("or", "over"), ("or", "more"), ("or", "older"), ("or", "below"), ("or", "under"), ("or", "less"), ("or", "younger"), ("and", "above"), ("and", "over")}
LIMIT_PHRASE = re.compile(r"(?:to the (?:maximum |full |fullest )?extent|in the event|in case|on (?:the )?condition|in excess of|(?:above|over|under|below|aged|exceeding|at) [$€£¥₹]?\s?\d[\d.]*|(?:resulting|arising) (?:from|out of)|caused by|with (?:[a-z'’]+ ){0,3}(?:consent|approval|permission|authori[sz]ation)|from the (?:second|third|fourth|fifth) (?:year|month|day|week)|(?:that|which) (?:is|are) (?:(?:medically|strictly|reasonably) )?(?:necessary|required|preapproved|approved|authori[sz]ed|prescribed)|at (?:the|its|our|their) (?:sole |absolute )?discretion|capped at|limited to|with the exception|net of|in part|in (?:exceptional|limited|certain|rare|special|some) (?:cases|circumstances|situations)|in the absence|as soon as|following (?:an?|the|\d+|receipt|completion|approval|notice)|on (?:receipt|proof|payment|demand)|(?:which|that) (?:exceeds?|is over|are over)|had (?:it|he|she|they|we|you|the \w+) been|in (?:\w+ )?(?:instal|install)ments?|by (?:the end of |\d+ (?:%|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))|for (?:the first|\d+ (?:hour|day|week|month|year)s?)|(?:from|starting|beginning) (?:(?:in|on|from) )?(?:19|20)\d\d)\b")
MONTH = re.compile(r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)$")
SAID = re.compile(r"\b(?:alleg(?:e|es|ed|edly)|(?:\w+s claim|claimed|argue[sd]?|assert(?:s|ed)?|conten(?:ds|ded)|insist(?:s|ed)?|(?:falsely|wrongly) \w+) that|(?:myth|misconception|fallacy|rumou?r|untrue|wrong|incorrect|mistaken|doubt(?:s|ed|ful)?|disagree[sd]?|disput(?:e|es|ed)|den(?:y|ies|ied)|propos(?:al|e|es|ed)|recommend(?:s|ed)?|suggest(?:s|ed)?|unlikely|unclear|uncertain)(?: to (?:say|claim|think))? that|(?:wrong|incorrect|false|untrue|misleading|inaccurate|mistaken|mistake|error) to (?:say|claim|think|suggest|assume|state|believe|conclude)|remains to be \w+ (?:that|whether|if)|(?:dismiss|reject)(?:s|ed|es) (?:the|an?|his|her|its|their|any|all) (?:\w+ )?(?:claims?|arguments?|allegations?|suggestions?|ideas?|theory) that|(?:was|were|been|is|are) cleared of|rather than|instead of)(?: that)?(?: the| an?)?$")      # someone said it, or it's what doesn't happen. The document doesn't say it does
UNSURE = re.compile(r"\b(?:(?:little|limited|insufficient|weak|scant|inconclusive) evidence that|(?:critics|opponents|some|many|others|they|he|she) (?:say|says|said|argue|believe|think|fear)(?: that)?|(?:told|heard|testified|believe[sd]?|thinks?|thought|fear(?:s|ed)?|hope[sd]?|expect(?:s|ed)?|predict(?:s|ed)?|warn(?:s|ed)?) that|(?:everything|anything|everyone|anyone) but)(?: the| an?)?$"
                    r"|\b(?:plan(?:s|ned)?|expect(?:s|ed)?|aim(?:s|ed)?|hope[sd]?|intend(?:s|ed)?|want(?:s|ed)?|tr(?:y|ies|ied)|attempt(?:s|ed)?|threaten(?:s|ed)?|likely|yet|said|purport(?:s|ed)?) to$|\b(?:has|have|had) yet$|\b(?:we|they|it|he|she|you|insurer|company|policy|plan|law|rules?) used to$|\bat (?:its|their|his|her|our|your|the) (?:\w+ )?discretion$|\b(?:may|might|could)(?: have| be)?$")      # a plan or a belief isn't a fact, and "may pay" isn't "pay"
# "Director" isn't "acting director", and a proposed merger hasn't happened.
NOT_QUITE = re.compile(r"\b(?:vice|former|deputy|acting|interim|retired|ex|proposed|suspected|attempted|supposed|purported|so[- ]?called)$")
JOINS_ON = set("the a an that to by in on as for with under through upon within from of at and or if when it his her its their".split())      # "acting in good faith", "proposed the merger"
TAKES_BACK = {"however", "but", "except", "unless"}
# The next sentence can take it back too: "We pay for glasses. This does not apply to adults."
TAKEN_BACK = re.compile(r"(?:this|these|the (?:above|foregoing))(?: (?:section|subsection|clause|rule|paragraph|article|provision|sentence|cover|benefit|right|duty|requirement|limit|exception|policy))? (?:(?:do|does|did|shall|will) not apply|no longer appl(?:y|ies)|(?:only appl(?:y|ies)|appl(?:y|ies) only)|(?:is|are|was|were|(?:has|have) been) (?:now |since )?(?:repealed|superseded|revoked|withdrawn|deleted|suspended))\b")
CONDITIONS = {"if", "unless", "except", "subject", "provided", "until"}      # a sentence can also start with one
OPENS = CONDITIONS | {"where", "when", "whenever", "once", "during", "without"}
FORMERLY = re.compile(r"(?:previously|formerly|historically|originally|(?:until|before|prior to) (?:19|20)\d\d|in theory|(?:under|in) the (?:old|former|previous|earlier|repealed|superseded) |(?:from|after|starting|effective|beginning|as of|with effect from) (?:\d{1,2} )?(?:" + MONTH.pattern[:-1] + r" )?(?:\d{1,2} )?(?:19|20)\d\d\b|according to (?:the )?(?:plaintiff|defendant|claimant|applicant|complain(?:t|ant)|critics|opponents|rumou?rs?)\b)")      # an old rule, one that starts later, or one side of a dispute
BIGGER = set("hundred thousand million billion trillion lakh crore % ‰".split())      # "$5" isn't "$5 million"
SHORT_BIG = set("k m mn b bn t tn trn l cr x".split())
SCALE = {"thousand": 10**3, "lakh": 10**5, "million": 10**6, "crore": 10**7, "billion": 10**9, "trillion": 10**12}
UNITS = set("day days week weeks month months year years hour hours minute minutes am pm mg mcg g kg ml l km cm mm m mph kmh kb mb gb tb miles metres meters feet inches times bps basis working business calendar acres hectares micrograms milligrams grams kilograms kilometres kilometers millilitres milliliters litres liters tonnes percentage consecutive".split())
# Limits an ellipsis can hide without a "not": "will pay ... $500" from "will pay at least $500".
HIDDEN_LIMIT = re.compile(r"\b(?:at (?:least|most)|up to|(?:less|more|fewer) than|half|part of|limited to|restricted to|save (?:for|those|where|that|as)|business|working|partly|partially|sometimes|normally|usually|generally|maximum|minimum|limited|temporary|temporarily|other than|apart from|capped at|in (?:exceptional|limited|certain|rare|special|some) (?:cases|circumstances|situations)|with (?:[a-z'’]+ ){0,3}(?:consent|approval|permission))\b")
SECOND_AMOUNT = re.compile(r"%?\s+to\s+[$€£₹]?\d[\d.,]*\s*%?|%?\s*\((?:(?:or|but|and)\s+)?(?:[$€£₹]\s?\d[^()]{0,40}|\d[\d.,]*\s*(?:%|(?:hours?|days?|weeks?|months?|years?|working|business)\b)[^()]{0,40})\)", re.I)
RANGE_END = re.compile(r"\s*[-–—‐‑−]\s*[$€£¥₹]?\s?\d[\d.,]*\s*(?:%|(?:k|mn?|bn?|trn?|tn|cr|l|thousand|million|billion|trillion|lakh|crore)\b)", re.I)
MAYBE = {"may", "might", "could", "should"}      # "The insurer ... pay", from "the insurer may pay"
# The same limits just before a quote that starts with the amount, and what an amount at the end of a quote is counted in.
SIZED = re.compile(r"(?:\bnot? )?\b(?:at (?:least|most)|(?:more|less|fewer|greater|higher|lower) than|up to|over|under|exceeding|about|around|approximately|roughly|nearly|almost|(?:maximum|minimum)(?: of)?|start(?:s|ing)? (?:at|from)|(?:prices?|fees?|fares?|rates?|costs?|premiums?) from)$")
RATE = re.compile(r"(?:per|pa|pm|plus|above|each|every|annually|monthly|weekly|daily|(?:twice|\d+ times) (?:an?|per|each|every|daily|weekly)|of (?:each|every)|in (?:thousands|millions|billions|lakhs?|crores?)|an? (?:hour|day|night|week|month|quarter|year|visit|person))\b")
DASHES = set("-–—‐‑−")
NUMBERED = set("section sections clause clauses article articles chapter part rule regulation paragraph para schedule appendix annex table figure page step item".split())      # "section 12." can be a heading
SHORT_FORMS = set("eg ie etc mr mrs ms dr inc ltd co corp vs st no art sec fig cf al".split())      # a full stop after these doesn't end a sentence
GAP = re.compile(r"\[\s*(?:\.\.\.|…)\s*\]|\.\s?\.\s?\.\.?|…|\[[^\]\w]*\]")
SHOWS_STOP = re.compile(r"[^\W_][\"”’)\]]*[.!?]\s*(?:\[?\s*(?:\.\s?\.\s?\.|…))")      # "in writing. ... the insurer": the quote itself shows the sentence ended
SPLIT = re.compile(r"(?<=[^\W\d_])[-‐‑\u00ad]\s+(?=[^\W\d_A-Z])(?!(?:and|or|to)\b)")      # "au- thenticator", copied from a PDF where the word ran over two lines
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
    same_sentence = lambda a, b, ends=".;:!?": b not in source.bullets and not re.search(f"[{ends}]", source.text[w[a].end:w[b].start])
    if first and negative(w[first - 1].text) and same_sentence(first - 1, first, ".;!?" if w[first - 1].text in ("not", "never") else ".;:!?"): return f'the word just before the quote is "{w[first - 1].text}"'
    lead = _list_start(source, first)
    if lead is not None and w[lead].text in ("not", "never"): return f'the list it comes from starts "{source.original(max(0, lead - 3), lead)}"'
    if last + 1 < len(w) and w[last + 1].text in ("not", "never", "no", "nothing", "none", "nobody") and not _new_heading(source, last + 1) and same_sentence(last, last + 1, ".;:!?,"): return f'the word just after the quote is "{w[last + 1].text}"'
    return None


def _new_heading(source: Source, i: int) -> bool:
    """ "No claims bonus" on its own line under "Hospital bills" starts something new, even without a full stop in between."""
    w, text = source.words, source.text
    return "\n" in text[w[i - 1].end:w[i].start] and text[w[i].start].isupper() and text[w[i].start + 1:w[i].start + 2].islower()


def _limit(source: Source, i: int) -> bool:
    """ "only if", "up to", or a second amount: "$500 or 10% of the claim, whichever is higher"."""
    amount = lambda k: k < len(source.words) and source.words[k].text[0].isdigit()
    if source.words[i].text == "or" and i and (amount(i - 1) or source.words[i - 1].text == "%") and (amount(i + 1) or i + 1 < len(source.words) and source.words[i + 1].text in MONEY): return True
    next_two = tuple(w.text for w in source.words[i:i + 2])
    if next_two in (("to", "a"), ("for", "a")): return i + 2 < len(source.words) and source.words[i + 2].text in ("maximum", "minimum", "limit", "total")
    if source.words[i].text == "or" and any(w.text == "whichever" for w in source.words[i:i + 8]): return True
    return source.words[i].text in GOES_ON or next_two in LIMIT_PAIRS or bool(LIMIT_PHRASE.match(" ".join(w.text for w in source.words[i:i + 6])))


def _half_number(source: Source, first: int) -> str | None:
    """A quote that starts inside an amount: "two hundred" from "one thousand two hundred", or "60 days" from "30 to 60 days"."""
    w = source.words
    if first and w[first].text[0].isdigit() and w[first - 1].text[-1].isdigit() and source.text[w[first - 1].end:w[first].start] == ":": return f'the number starts earlier: "{source.original(first - 1, first)}"'
    number = first + (w[first].text in MONEY)
    if not first or number == len(w) or not w[number].text[0].isdigit(): return None
    joined, before = source.text[w[first - 1].end:w[first].start].strip(), first - 1
    if joined in DASHES and joined or not joined and w[before].text == "to" and before: before -= w[before].text == "to"
    elif joined or w[before].text not in BIGGER - {"%", "‰"}: return None
    return f'the number starts earlier: "{source.original(before, number)}"' if w[before].text[0].isdigit() or w[before].text in BIGGER else None


def _cut_number(source: Source, last: int) -> str | None:
    """A quote or a piece of one that stops inside an amount: "$5" from "$5 million", or "30" from "30%" or "30 to 60"."""
    w = source.words
    if w[last].text[-1].isdigit():
        if re.match(r":\d", source.text[w[last].end:]): return f'the number goes on: "{source.original(last, last + 1)}"'      # 5:30, or 1:10
        if m := re.match(r"(?:[\u00a0\u202f ]\d{3})+(?![\d.,]*\d)", source.text[w[last].end:]):      # 1 000 000, the way French and Swiss texts write it
            sure = len(m[0]) > 4 or m[0][0] != " " or last and w[last - 1].text in MONEY
            if sure and len(w[last].text) <= 3: return f'the number goes on: "{source.text[w[last].start:w[last].end] + m[0]}"'
        if last > 1 and w[last - 1].text == "between" or last > 2 and w[last - 2].text == "between" and w[last - 1].text in MONEY:
            return f'the range goes on: "{source.original(last - 1, min(last + 2, len(w) - 1))}"'
    if last > 1 and last + 1 < len(w) and w[last].text == "%" and w[last - 2].text == "between" and w[last - 1].text[0].isdigit():
        return f'the range goes on: "{source.original(last - 2, min(last + 3, len(w) - 1))}"'      # "between 5%"
    if last and w[last].text in BIGGER and w[last - 1].text[-1].isdigit() and (m := RANGE_END.match(source.text, w[last].end)):
        return f'the number goes on: "{source.text[w[last - 1].start:w[last].end] + m[0]}"'      # "£30k" from "£30k-£40k"
    if last + 1 < len(w) and w[last].text[-1].isdigit():
        joined = source.text[w[last].end:w[last + 1].start].strip(); to = last + 1 + (w[last + 1].text == "to")
        end = to + (to < len(w) and w[to].text in MONEY)
        if (joined in DASHES and joined or not joined and to > last + 1) and end < len(w) and w[end].text[0].isdigit(): return f'the number goes on: "{source.original(last, end)}"'
    if last and last + 2 < len(w) and w[last].text in SCALE and w[last - 1].text.isdigit() and w[last + 1].text.isdigit() and re.match(r"(?:\s+and)?\s+[a-z]", source.text[w[last].end:]):
        return f'the number goes on: "{source.original(last - 1, last + 1)}"'            # "one thousand" from "one thousand five hundred"
    if last + 1 == len(w) or not w[last].text[-1].isdigit() or source.text[w[last].end:w[last + 1].start].strip(" \n\t-"): return None
    after = w[last + 1].text
    short = after in SHORT_BIG and w[last].end == w[last + 1].start                    # 5m, 20k
    return f'the number goes on: "{source.original(last, last + 1)}"' if after in BIGGER or short or after[0] == "^" or "/" in after else None


def _list_start(source: Source, first: int) -> int | None:
    """For a quote that starts at a list item, the last word before the list: "not" in "The insurer shall not: (a) ... (b) ..."."""
    kind = lambda t: "1" if t.isdigit() else "i" if set(t) <= set("ivx") else "a"
    w = source.words
    if first in source.labels: first += 1                                              # the quote includes the item's own number
    if first in source.bullets: return _bullets_start(source, first)
    if first - 1 not in source.labels: return None
    want = kind(w[first - 1].text)
    for i in range(first - 1, max(0, first - 400), -1):
        if i in source.labels and w[i].text == want and ":" in source.text[w[i - 1].end:w[i].start]: return i - 1
    return None


def _bullets_start(source: Source, first: int) -> int | None:
    """The same for bullet points. A line that starts with a capital and has no bullet is a new heading, so the list ends there."""
    w = source.words
    for i in range(first, max(0, first - 400), -1):
        between = source.text[w[i - 1].end:w[i].start]
        if i in source.bullets and ":" in between: return i - 1
        if i not in source.bullets and "\n" in between and source.text[w[i].start].isupper(): return None
    return None


def _heading_and_item(wanted: list[str], source: Source) -> list[tuple[int, list[int]]]:
    """ "We will not pay for cosmetic surgery", when the source has "We will not pay for:" above a list and "Cosmetic surgery" as its second item."""
    w, out, size = source.words, [], len(wanted)
    for item in sorted({i + 1 for i in source.labels} | source.bullets):
        if item >= len(w) or w[item].text not in wanted or (lead := _list_start(source, item)) is None: continue
        for k in range(1, size):
            if wanted[k - 1] != w[lead].text or k > lead + 1 or wanted[:k] != [x.text for x in w[lead - k + 1:lead + 1]]: continue
            for start in {item, item - 1 if item - 1 in source.labels else item}:
                if wanted[k:] == [x.text for x in w[start:start + size - k]]: out.append((lead - k + 1, [lead, start, start + size - k - 1]))
    return out


def _condition(source: Source, first: int, last: int) -> list[str]:
    """The quote is real, but its sentence says something more that the reader should see."""
    return _before(source, first) + (_after(source, last) or _footnote(source, last)) + _question(source, first, last)


def _question(source: Source, first: int, last: int) -> list[str]:
    """ "the insurer required to pay the claim", from "Was the insurer required to pay the claim?" """
    begins = not first or re.search(r"[.;:!?]|\n\s*\n", source.text[source.words[first - 1].end:source.words[first].start])
    end = re.match(r"[^.;:!?\n]*(?:\n(?!\s*\n)[^.;:!?\n]*)*\?", source.text[source.words[last].end:][:300])
    return ['note: it comes from a question'] if end and not begins else []


def _footnote(source: Source, last: int) -> list[str]:
    """ "The insurer will pay hospital bills*", with "* Subject to a 20% co-payment" lower down."""
    at = source.words[last].end; m = re.match(r"[.,;:]?([*†‡])(?![*\w])", source.text[at:at + 3])
    if not m or m[1] == "*" and source.text[source.text.rfind("\n", 0, at) + 1:at].count("*") % 2: return []      # *italics* in Markdown
    note = re.search(rf"^[ \t]*{re.escape(m[1])}(?![*†‡])[ \t]*(\S[^\n]{{3,80}})", source.text[at + m.end():], re.M)
    return [f'note: it has a footnote "{note[1].strip()}"'] if note else []


def _before(source: Source, first: int) -> list[str]:
    w = source.words
    lead = _list_start(source, first)
    if lead is not None:
        begin = lead
        while begin and lead - begin < 15 and not re.search(r"[.;:!?]", source.text[w[begin - 1].end:w[begin].start]): begin -= 1
        if any(negative(x.text) or x.text.startswith(("exclu", "exempt")) for x in w[begin:lead + 1]): return [f'note: the list it comes from starts "{source.original(begin, lead)}"']
    near = first - 2 if first > 1 and w[first - 1].text in ("the", "a", "an", "that") else first - 1
    if near >= 0 and w[near].text in CONDITIONS | {"whether"} and (w[near].text != "provided" or w[first - 1].text == "that") and not re.search(r"[.;:!?,]", source.text[w[near].end:w[first].start]):
        return [f'note: just before the quote it says "{source.original(near, first - 1)}"']      # "if the member has paid" isn't "the member has paid"
    lead_in = [x.text for x in w[max(0, first - 6):first]]
    while lead_in and re.search(r"[.;:!?,]", source.text[w[first - len(lead_in)].end:w[first].start]): lead_in.pop(0)
    if m := SAID.search(" ".join(lead_in)):
        return [f'note: just before the quote it says "{source.original(first - len(m[0].split()), first - 1)}"']
    if (m := UNSURE.search(" ".join(lead_in))) and source.text[w[at := first - len(m[0].split())].start:w[at].end] != "May":      # the month
        return [f'note: just before the quote it says "{source.original(at, first - 1)}"']
    if (m := NOT_QUITE.search(" ".join(lead_in))) and w[first].text not in JOINS_ON:
        return [f'note: just before the quote it says "{source.original(first - len(m[0].split()), first - 1)}"']
    amount = w[first].text[0].isdigit() or w[first].text in MONEY
    if (amount or w[first].text == "half") and (m := SIZED.search(" ".join(lead_in))) or not amount and (m := re.search(r"\b(?:only|some|few|most)$", " ".join(lead_in))):
        return [f'note: just before the quote it says "{source.original(first - len(m[0].split()), first - 1)}"']
    clear, commas = True, 0                                                            # no comma yet between here and the quote
    for i in range(first - 1, max(-1, first - 40), -1):
        between = source.text[w[i].end:w[i + 1].start]
        if i + 1 in source.bullets or re.search(r"[.;:!?]", between): return _under_heading(source, i) if re.match(r":\s", between) else _repealed(source, i) or _opens_with(source, i + 1, first)
        aside = "," in between and w[i].text in ("not", "never")                       # "shall not, in any event, pay"
        commas += "," in between; clear = not commas
        aside = aside or commas == 2 and w[i].text in ("no", "neither", "none", "nobody", "nothing")      # "No claim, however small, will be paid"
        if first - i < 5 and clear and TURNS.match(w[i].text): return [f'note: just before the quote it says "{source.original(i, first - 1)}"']
        if first - i < 13 and (clear or aside) and negative(w[i].text): return [f'note: just before the quote it says "{source.original(i, first - 1)}"']      # "No such" in "No such claim will be paid"
    return _opens_with(source, 0, first) if first < 40 else []


def _under_heading(source: Source, last: int) -> list[str]:
    """ "Not covered: loss from flood". `last` is the word before the colon."""
    w, begin = source.words, last
    while begin and last - begin < 8 and not re.search(r"[.;:!?\n]", source.text[w[begin - 1].end:w[begin].start]): begin -= 1
    return [f'note: it follows "{source.original(begin, last)}:"'] if last - begin < 8 and any(negative(x.text) or x.text.startswith(("exclu", "exempt", "example", "hypothe", "draft")) for x in w[begin:last + 1]) else []


REPEALED = re.compile(r"(?:this|the (?:following|next)) .{0,40}\b(?:(?:is|are|was|were|been) (?:now )?(?:repealed|superseded|revoked|withdrawn|deleted|void|suspended)|no longer (?:applies|apply|valid|in force))$")


def _repealed(source: Source, last: int) -> list[str]:
    """ "This section is repealed. The member shall pay". `last` is the word that ends the sentence before the quote's own."""
    w, begin = source.words, last
    while begin and last - begin < 12 and not re.search(r"[.;:!?]", source.text[w[begin - 1].end:w[begin].start]): begin -= 1
    return [f'note: the sentence before it says "{source.original(begin, last)}"'] if REPEALED.fullmatch(" ".join(x.text for x in w[begin:last + 1])) else []


def _opens_with(source: Source, start: int, first: int) -> list[str]:
    """ "If you are over 65, we pay half": a quote of the second part should show the first."""
    w = source.words
    opens = start < first and (w[start].text in CONDITIONS or "," in source.text[w[start].end:w[first].start] and (w[start].text in OPENS or [x.text for x in w[start:start + 3]] == ["in", "the", "event"] or FORMERLY.match(" ".join(x.text for x in w[start:min(start + 6, first)]))))
    return [f'note: the sentence starts "{source.original(start, min(first - 1, start + 11))}"'] if opens else []


def _after(source: Source, last: int) -> list[str]:
    w = source.words
    if last + 1 in source.bullets or last + 1 < len(w) and _new_heading(source, last + 1): return []
    if last + 1 < len(w) and w[last + 1].text in ("not", "never") and "," in source.text[w[last].end:w[last + 1].start]:
        return [f'note: the sentence goes on "{source.original(last + 1, min(last + 6, len(w) - 1))}"']
    between = source.text[w[last].end:w[last + 1].start] if last + 1 < len(w) else ""
    if last + 1 < len(w) and w[last].text[-1].isdigit() and (w[last + 1].text in UNITS and not between.strip(" \n\t-") or between.strip() == "°"):
        return [f'note: the sentence goes on "{source.original(last, last + 1)}"']
    if re.fullmatch(r"(?:19|20)\d\d", w[last + 1].text if last + 1 < len(w) else "") and re.fullmatch(r",?\s+", between) and any(MONTH.match(x.text) for x in w[max(0, last - 1):last + 1]):
        return [f'note: the sentence goes on "{source.original(last, last + 1)}"']      # "3 March" from "3 March 2026"
    if last + 1 < len(w) and (w[last].text[-1].isdigit() or w[last].text == "%" or last and w[last].text in UNITS and w[last - 1].text[-1].isdigit()) and (between.strip() == "/" and w[last + 1].text.isalpha() or re.fullmatch(r"[ \t\u00a0]*\n?[ \t]*\(?", between) and RATE.match(" ".join(x.text for x in w[last + 1:last + 3]))):
        return [f'note: the sentence goes on "{source.original(last, min(last + 2, len(w) - 1))}"']
    if (w[last].text[-1].isdigit() or w[last].text in UNITS | SCALE.keys() | {"%"}) and (m := SECOND_AMOUNT.match(source.text, w[last].end)):      # "from 5% to 7%", or "30 days (60 days for theft)"
        return [f'note: the sentence goes on "{" ".join(m[0].split())}"']
    if between and (w[last + 1].text in TAKES_BACK and re.search(r"[.;]", between) or w[last + 1].text in CONDITIONS and re.fullmatch(r"\s*;\s*", between)
                    or "." in between and not re.search(r"\n\s*\n", between) and TAKEN_BACK.match(" ".join(x.text for x in w[last + 1:last + 8]))):      # "We pay hospital bills. However, room rent is not covered."
        return [f'note: the next part starts "{source.original(last + 1, min(last + 6, len(w) - 1))}"']
    if last + 1 < len(w) and _limit(source, last + 1) and not re.search(r"[.;:!?]", between):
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
    """True when the quote is the source word for word, apart from list labels such as (a) and citation marks such as [12]."""
    return any([w for i, w in enumerate(actual, first) if i not in skip] == wanted for skip in (source.labels, source.citations, source.labels | source.citations))


def _same_letters(wanted: list[str], actual: list[str]) -> bool:
    """True when only the spaces differ: "policy holder" and "policyholder", or "at- tributes" copied from a PDF. Numbers and words like "not" must match as they are."""
    for tag, a, b, c, d in SequenceMatcher(None, wanted, actual, autojunk=False).get_opcodes():
        q, s = wanted[a:b], actual[c:d]
        if tag != "equal" and ("".join(q) != "".join(s) or any(not x.isalpha() or negative(x) or x in STRENGTH for x in q + s)): return False
    return True


def _wrong_page(pages: tuple, where: int) -> str:
    return f"answer says page {pages[0] if pages[0] == pages[1] else f'{pages[0]}-{pages[1]}'}, the quote is on page {where}"


def _tidy(quote: str) -> str:
    quote = re.sub(r"\[(\w)\](?=\w)", r"\1", IN_WORD.sub("", quote))                     # [T]he becomes The
    return re.sub(r"\s*[\[(](?:sic|(?:my |our )?(?:emphasis|italics|bold)(?: (?:added|mine|ours|in original))?)[\])]", "", quote, flags=re.I)


def _pieces(quote: str) -> list[list[str]]:
    return [p for p in ([w.text for w in words(x)] for x in GAP.split(_tidy(quote))) if p]


def _starts_sentence(source: Source, i: int) -> bool:
    """A capital, or a clause number on a new line with a capital after it: "1.2 We will pay"."""
    w, text = source.words, source.text
    numbered = w[i].text[0].isdigit() and i + 1 < len(w) and "\n" in text[w[i - 1].end:w[i].start]
    return text[w[i + numbered].start].isupper()


def _sentence_ends(source: Source, i: int) -> bool:
    w = source.words
    return (re.match(r"\s?[\"”’)\]]*[.!?][\"”’)\]]*\s+[\"“‘(\[]*$", source.text[w[i].end:w[i + 1].start]) is not None
            and _starts_sentence(source, i + 1) and w[i].text not in SHORT_FORMS
            and (len(w[i].text) > 1 or w[i].text.isdigit() and i > 0 and i not in source.labels and "\n" not in source.text[w[i - 1].end:w[i].start]))      # "in phase 2. The drug", but not the "2." of a list


def _joins_sentences(source: Source, a: int, b: int) -> bool:
    """ "We will pay ... dental bills", when the source says "We will pay hospital bills. You must pay dental bills."
    True if a sentence ends inside the gap and the quote picks up again in the middle of a later one. List items are fine."""
    w = source.words
    if any(i in source.labels or i in source.bullets for i in range(a + 1, b + 1)): return False
    ends = [i for i in range(a, b) if _sentence_ends(source, i)]
    if not ends: return False
    begins = ends[-1] + 1
    return b not in (begins, begins + 1 if w[begins].text[0].isdigit() else begins)     # the quote may leave out a clause number


def _numbered_heading(source: Source, i: int) -> bool:
    """ "Section 12." or "Under section 12." on its own is a heading. In "fees are listed in Schedule 4. Members pay" it ends a sentence."""
    w = source.words
    if not i or w[i - 1].text not in NUMBERED or not w[i].text[0].isdigit(): return False
    return i < 3 or any(re.search(r"[.;:!?\n][^\w]*$", source.text[w[k - 1].end:w[k].start]) for k in (i - 1, i - 2))


def _runs_on(quote: str, source: Source, starts: list[int], ends: list[int]) -> str | None:
    """ "will not pay dental care", when the source says "will not pay. Dental care is covered." The quote has to show the break in some way."""
    w, quote = source.words, _tidy(quote); parts = [p for p in GAP.split(quote) if words(p)]
    if len(parts) != len(starts): return None
    for part, first, last in zip(parts, starts, ends):
        q = words(part)
        if len(q) != last - first + 1: continue
        for i in range(first, last):
            if i + 1 in source.labels or i + 1 in source.bullets or not _sentence_ends(source, i) or _numbered_heading(source, i): continue
            between, after = part[q[i - first].end:q[i - first + 1].start], part[q[i - first + 1].start]
            if not re.search(r"[.;:!?\n|/•–—]", between) and after.islower(): return f'a sentence ends inside the quote, after "{source.original(max(first, i - 2), i)}"'
    return None


def _bare_loss(quote: str, source: Source, starts: list[int], ends: list[int]) -> list[str]:
    """ "income was 1,234", when the source says "income was (1,234)". Accounts write a loss that way."""
    parts = [p for p in GAP.split(_tidy(quote)) if words(p)]
    if len(parts) != len(starts): return []
    for part, first, last in zip(parts, starts, ends):
        q = words(part)
        if len(q) != last - first + 1: continue
        for i, said in enumerate(q, first):
            w = source.words[i]; around = source.text[max(0, w.start - 1):w.end + 12]
            if re.match(r"\((?:\d{1,3}(?:,\d{3})+(?:\.\d+)?\)|\d+(?:\.\d+)?\)\s?(?:%|(?:thousand|million|billion|[mb]n?)\b))", around) and part[said.end:said.end + 1] != ")":
                return [f'note: the source has ({source.original(i, i)}) in brackets, which can mean a loss']
    return []


def _judge(quote: str, source: Source, first: int, ends: list[int]) -> Check:
    """The words are there. `ends` is the last word of the first piece, then the first and last word of each piece after it."""
    text, where = source.original(first, ends[-1]), source.page(first)
    edge = (_cut_at_not(source, first, ends[-1]) or next(filter(None, (_cut_number(source, e) for e in ends[::2])), None)
            or next(filter(None, (_half_number(source, s) for s in [first] + ends[1::2])), None) or _runs_on(quote, source, [first] + ends[1::2], ends[::2]))
    if edge: return Check(quote, CUT, where, text, [edge])
    gaps = [(a, b) for a, b in zip(ends[::2], ends[1::2]) if _list_start(source, b) != a]      # other items of the same list can be left out
    hidden = [w.text for a, b in gaps for w in source.words[a + 1:b]]
    if lost := [w for w in hidden if negative(w)]: return Check(quote, CUT, where, text, [f'the part left out contains "{lost[0]}"'])
    joins = [_joins_sentences(source, a, b) for a, b in gaps]
    if any(joins) and not SHOWS_STOP.search(quote): return Check(quote, CUT, where, text, ['the "..." joins parts of two different sentences'])
    turned = [f'note: the part left out contains "{w}"' for w in hidden if TURNS.match(w)][:1]
    limits = turned or [f'note: the part left out contains "{w}"' for w in hidden if w in LIMITS][:1] or [f'note: the part left out contains "{m[0]}"' for m in [HIDDEN_LIMIT.search(" ".join(hidden))] if m] or [f'note: the part left out contains "{source.words[b - 1].text}"' for a, b in gaps if b - a > 1 and source.words[b - 1].text in MAYBE][:1] or ['note: the "..." skips to a later sentence'] * any(joins)
    if numbers := [source.original(i, i) for a, b in gaps for i in range(a + 1, b) if source.words[i].text[0].isdigit() and i not in source.labels]:
        limits.append(f'note: the part left out has other numbers in it: {", ".join(numbers[:3])}')
    return Check(quote, FOUND if len(ends) == 1 else SHORTENED, where, text, limits + _bare_loss(quote, source, [first] + ends[1::2], ends[::2]) + _condition(source, first, ends[-1]))


_NTHS = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split()
_NTH = {w: n for n, w in enumerate(_NTHS, 1)} | {t + w: n + i for n, t in ((20, "twenty"), (30, "thirty")) for i, w in enumerate(_NTHS[:9], 1)} | {"thirtieth": 30}
_TH = {w: f"{n} {'th' if 10 < n < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}" for w, n in _NTH.items()}
_TO_WORD = {n: w for w, n in _TH.items()}
OTHER_FORMS = [(f"({'|'.join(_TH)})", lambda m: _TH[m[1]]), (f"({'|'.join(_TO_WORD)})", lambda m: _TO_WORD[m[1]]),      # 1st and first
               (r"(\d{1,2}) 00 (am|pm)", r"\1 \2"), (r"(\d{1,2}) (am|pm)", r"\1 00 \2"),                              # 5:00 pm and 5 pm
               (r"(\d+\.\d*?)\.?0+ %", lambda m: m[1].rstrip(".") + " %"), (r"(\d+\.\d) %", r"\g<1>0 %"), (r"(\d+) %", r"\1.0 %"),      # 7.50% and 7.5%
               (rf"(\d+)\.0 ({'|'.join(SCALE)})", r"\1 \2"), (rf"(\d+) ({'|'.join(SCALE)})", r"\1.0 \2"),                  # $5.0 million and $5 million
               (r"\$ (\S+)", r"usd \1"), (r"\$ (\S+(?: (?:thousand|million|billion))?)", r"\1 dollars"), (r"(\S*\d\S*(?: (?:thousand|million|billion))?) dollars", r"$ \1"),
               (r"€ (\S+(?: (?:thousand|million|billion))?)", r"\1 euros"), (r"(\S*\d\S*(?: (?:thousand|million|billion))?) euros", r"€ \1"),
               (r"([€£]) (\S+)", r"\2 \1"), (r"(\S*\d\S*) ([€£])", r"\2 \1"),                                          # 500 EUR and €500
               (r"₹ (\S+(?: (?:lakh|crore))?)", r"\1 rupees"), (r"(\S*\d\S*(?: (?:lakh|crore))?) rupees", r"₹ \1")]


def _other_amounts(pieces: list[list[str]]):
    """The same amounts written the other ways: "10 lakh" and "10,00,000", "$5 million" and "$5,000,000", or "1st" and "first"."""
    text = "\x1e".join(" ".join(p) for p in pieces)
    plain = lambda n: format(n.normalize(), "f")
    ways = [re.sub(rf"(?<![^ \x1e])(\d+(?:\.\d+)?) ({'|'.join(SCALE)})(?![^ \x1e])", lambda m: plain(Decimal(m[1]) * SCALE[m[2]]), text)]
    ways += [re.sub(r"(?<![^ \x1e])\d{4,}(?![^ \x1e])", lambda m: f"{plain(Decimal(m[0]) / n)} {name}" if int(m[0]) >= n else m[0], ways[0]) for name, n in SCALE.items()]
    ways += [re.sub(r"(?<![^ \x1e])\d{4,}(?![^ \x1e])", lambda m: f"{int(m[0]):,}".replace(",", " "), text), re.sub(r"(?<![^ \x1e])[1-9]\d{0,2}(?: \d{3})+(?![^ \x1e])", lambda m: m[0].replace(" ", ""), text)]      # 5,000 and 5 000
    ways += [re.sub(rf"(?<![^ \x1e]){a}(?![^ \x1e])", b, text) for a, b in OTHER_FORMS]
    return [[p.split(" ") for p in x.split("\x1e")] for x in dict.fromkeys(ways) if x != text]


def _places(pieces: list[list[str]], source: Source) -> list[tuple[int, list[int]]]:
    """Every place where the pieces follow each other in the source."""
    matches, at = [], source.find(pieces[0])
    while at >= 0:
        ends, here = [at + len(pieces[0]) - 1], at
        for p in pieces[1:]:
            nxt = source.find(p, ends[-1] + 1)
            if nxt < 0 or nxt - ends[-1] - 1 > MAX_GAP: here = None; break
            ends += [nxt, nxt + len(p) - 1]
        if here is not None: matches.append((at, ends))
        at = source.find(pieces[0], at + 1)
    return matches


def check(quote: str, source: Source, page: int | str | tuple[int, int] | None = None, least: int = 4) -> Check:
    """`page` is the page the answer claims, if it gives one: 3, "p. 3", "3-4" or (3, 4). `least` is the fewest words that count as evidence."""
    page = page if isinstance(page, tuple) else page_number(page)
    pieces, pages = _pieces(quote), page if isinstance(page, tuple) else (page, page)
    on = lambda first, last: page is None or source.page(first) <= pages[1] and pages[0] <= source.page(last)
    if sum(map(len, pieces)) < least: return Check(quote, TOO_SHORT)
    matches = _places(pieces, source) or next(filter(None, (_places(p, source) for p in _other_amounts(pieces))), [])
    if not matches and len(pieces) == 1: matches = _heading_and_item(pieces[0], source)
    if matches:
        on_page = [m for m in matches if on(m[0], m[1][-1])]
        if not on_page:
            first, ends = matches[0]; where = source.page(first)
            return Check(quote, WRONG_PAGE, where, source.original(first, ends[-1]), [_wrong_page(pages, where)])
        # The same words can be there twice, once after "not" and once on their own. The quote is honest if any one place is.
        return min((_judge(quote, source, first, ends) for first, ends in on_page), key=lambda c: (not c.ok, len(c.differences)))
    if (joined := SPLIT.sub("", unescape(quote))) != quote: return replace(check(joined, source, page, 1), quote=quote)
    wanted = [w for p in pieces for w in p]
    if source.with_headers and _places(pieces, source.with_headers): return check(quote, source.with_headers, page, least)      # it quotes a header, or a line taken for one
    if near := _closest(wanted, source):
        first, last, _ = near
        actual = [w.text for w in source.words[first:last + 1]]
        if _only_labels_left_out(wanted, actual, first, source) or len(pieces) == 1 and _same_letters(wanted, actual):
            text, where = source.original(first, last), source.page(first)
            if not on(first, last): return Check(quote, WRONG_PAGE, where, text, [_wrong_page(pages, where)])
            if edge := _cut_at_not(source, first, last) or _cut_number(source, last) or _half_number(source, first): return Check(quote, CUT, where, text, [edge])
            return Check(quote, FOUND, where, text, _condition(source, first, last))
        if diff := _differences(wanted, actual):
            return Check(quote, CHANGED, source.page(first), source.original(first, last), diff)
    return Check(quote, MISSING)


# A straight quote opens only when no letter or digit comes before it, so 5" (inches) can't swallow the real quote after it.
PAGES = r"(?<![a-z])(?:p\.|pp\.|pg\.?|pages?|(?:pp?)(?=\s?\d))(?:\s*(?:no\.?|number|#))?:?[*_]{0,3}\s*(?P<page>\d+(?:\s*(?:[-–—,]|and|&)\s*\d+)?)"
AFTER = rf"(?:[*_]{{0,3}}[^\S\n]*(?:(?:,|[-–—]{{1,2}})?[^\S\n]*(?:on\s+|see\s+)?|[^\S\n]*[-–—]{{1,2}}[^\S\n]*(?!\s|(?:see|as|which|this|that|but|and|also|unlike)\b)[^()\[\]\n\"“”‘.;:|]{{1,50}}?(?:,|\()[^\S\n]*|(?:\n[^\S\n]*)?[\(\[][^()\[\]\n\"“‘]{{0,60}}?|[.,]?\n[^\S\n]*(?:[-*+•][^\S\n]+)?[*_]{{0,3}}(?:(?=pages?[*_]{{0,3}}:)|(?:source|reference|citation|location)[*_]{{0,3}}:[^\n\"“”.;]{{0,60}}?(?:\.(?:pdf|docx?|txt|md|html?)\b[^\n\"“”.;]{{0,30}}?)?)){PAGES})?"      # (page 3), (policy.pdf, page 3), or — Policy, page 3
BEFORE = re.compile(rf"{PAGES}(?:,?\s*(?:paragraph|para\.?|section|clause|line|§)\s*\d[\d.]*)?(?:\s*,|[^.;:!?\n\"“”|\d]{{0,50}}?(?::|\b(?:says|states|reads|puts it)\b(?:\s+that\b)?[,:]?))[\s*_]*$|(?:[\[(]|^[^\S\n]*(?:[-*+•#>]+[^\S\n]+)?[*_]{{0,3}}){PAGES.replace('<page>', '<page_alone>')}[\])]?[*_]{{0,3}}\s*[-–—]?\s*$", re.I | re.M)      # Page 3: / on page 3, / page 3 of the policy says / [page 3] / a line that is only "Page 3"
LATER = re.compile(rf"(?:[^\S\n]*(?:,[^\S\n]*)?(?:(?:is|was|as)[^\S\n]+)?(?:(?:found|appears|appearing|stated|located|given|shown|set out)[^\S\n]+)?(?:at|on)[^\S\n]+|[^\S\n]*[{{|][^\S\n]*|[^\S\n]*[.,;]?[^\S\n]*[\(\[](?=[^()\[\]\n]{{2,15}}[\)\]](?!\s*[\"“‘'«„]))|;[^\S\n]*(?=[^\n\"“‘«„]*(?:\n|\Z))){PAGES}", re.I)      # "..." appears on page 3
SOURCE_LINE = re.compile(rf"[\s>]*(?:(?:[–—]|--)[^\n\"“”]{{0,60}}?|[\(\[][^()\[\]\n\"“”]{{0,60}}?){PAGES}[^\n\"“”\w]*(?:\n|\Z)", re.I)      # a line of its own under a quote: "— Policy, page 3"
CURLY = re.compile(rf"“(?P<text>[^“”]{{8,}}?)”{AFTER}", re.I)      # may have straight quotes inside
LOW = re.compile(rf"„(?P<text>[^„“”\"]{{8,}}?)[“”\"]{AFTER}", re.I)
QUOTED = re.compile(rf"(?:[“«]|(?<![^\W_])\")(?P<text>[^“”«»\"]{{8,}}?)[”»\"]{AFTER}", re.I)
SINGLE = re.compile(rf"(?:‘|(?<![^\W_])')(?=\S)(?P<text>(?:[^'‘’\n]|(?<=\w)['’](?=\w)){{8,}}?)['’](?![^\W_]){AFTER}", re.I)      # the ' in "insurer's" doesn't end it


_LABEL = r"(?:(?:supporting|source|relevant|exact|original|verbatim)[ \t]+(?:text|passage|sentence)|(?:(?:exact|direct|verbatim|supporting|source|policy|relevant|original|key)[ \t]+)?(?:quotes?|quotations?|excerpts?)|verbatim)(?:[ \t]+from[ \t]+(?:the[ \t]+)?\w+)?(?:[ \t]*#?\d{1,2})?"
LABELLED = re.compile(rf"^(?P<label>[ \t]*(?:(?:[-*+•]|\d+[.)])[ \t]+)?[*_]{{0,3}}{_LABEL}[*_]{{0,3}}[ \t]*(?:[\(\[][^()\[\]\n]{{0,40}}[\)\]][*_]{{0,3}}[ \t]*)?:[*_]{{0,3}}[ \t]*(?:\n[ \t]*(?=[^\s|`]))?)(?P<text>[^\n]+?)(?P<page>[ \t]*[\(\[][^()\[\]\n]{{0,60}}?{PAGES.replace('?P<page>', '')}[\)\]])?[ \t]*$", re.I | re.M)
HEADED = re.compile(r"^(?P<label>[ \t]*(?:#{1,6}[ \t]*[*_]{0,3}|[*_]{2,3})(?:(?:exact|direct|supporting|source|relevant)[ \t]+)?quote[*_]{0,3}[ \t]*\n\s*)(?P<text>[^\s|#`][^\n]*)", re.I | re.M)      # "### Quote" with the words under it
NO_QUOTE = re.compile(r"(?:none|see (?:above|below|also|page)|as follows|n/?a|not (?:found|applicable|available|provided|stated|given)|no (?:\w+ )?(?:quotes?|quotation|text|passage|excerpt))\b", re.I)


def _mark(text: str, least: int) -> str:
    """Puts quote marks round text that a label or a table heading says is a quote, unless it has its own."""
    plain = text.strip(" \t*_`")
    if not plain or plain[0] in "\"'“‘«„>" or NO_QUOTE.match(plain) or re.search("[“”]", plain) or any(len(words(m["text"])) >= least for m in _quotations(plain)): return text
    return f"“{plain}”"


def _mark_unmarked(answer: str, least: int) -> str:
    """ "**Quote:** The insurer shall pay", and the cells under "Quote" in a table, have no quote marks for _quotations to find."""
    answer = HEADED.sub(lambda m: m["label"] + _mark(m["text"], least), answer)
    answer, column, lines = LABELLED.sub(lambda m: m["label"] + _mark(m["text"], least) + (m["page"] or ""), answer), None, []
    for line in answer.split("\n"):
        cells = line.split("|")
        if not line.lstrip().startswith("|"): column = None
        elif column is None: column = next((i for i, c in enumerate(cells) if re.fullmatch(_LABEL, c.strip(" \t*_"), re.I)), -1)
        elif 0 < column < len(cells) and re.search(r"\w", cells[column]): cells[column] = f" {_mark(cells[column], least).strip()} "; line = "|".join(cells)
        lines.append(line)
    return "\n".join(lines)


def _json_claims(answer: str) -> tuple[str, list[tuple[int, str, object]]]:
    """A model's JSON answer saved as text, whole or in a ``` block: the quotes and pages in it, and the rest of the answer."""
    found = []
    def take(m):
        try: claims = json.loads(m["json"])
        except ValueError: return m[0]
        claims = claims if isinstance(claims, list) else [claims]
        if not claims or not all(isinstance(c, dict) and isinstance(c.get("quote"), str) for c in claims): return m[0]
        found.extend((m.start(), c["quote"], page_number(c.get("page"))) for c in claims); return re.sub(r"[^\n]", " ", m[0])
    return re.sub(r"\A\s*(?P<json>[\[{].*[\]}])\s*\Z", take, re.sub(r"^```\w*[ \t]*\n(?P<json>\s*[\[{].*?)^```", take, answer, flags=re.S | re.M), flags=re.S), found


def _quotations(text: str) -> list[re.Match]:
    out = []
    for kind in (LOW, CURLY, QUOTED, SINGLE): out += [m for m in kind.finditer(text) if not any(m.start() < d.end() and d.start() < m.end() for d in out)]
    return sorted(out, key=re.Match.start)


def _page_of(m: re.Match, after: int = 0) -> int | tuple[int, int] | None:
    """`after` is where the quotation before this one ends, so its page isn't taken for this one's."""
    before = None if m["page"] else BEFORE.search(m.string, max(after, m.start() - 90), m.start())
    later = _later(m)
    return page_number(m["page"] or (before and (before["page"] or before["page_alone"])) or _page_column(m) or (later and later["page"]))


def _later(m: re.Match) -> re.Match | None:
    """A page that comes a few words after the quotation, or on a line under it."""
    under = SOURCE_LINE.match(m.string, m.end())
    return None if m["page"] else LATER.match(m.string, m.end()) or (under if under and "\n" in under[0].rstrip() else None)


def _page_column(m: re.Match) -> str | None:
    """In a table, the page is in the column headed "Page"."""
    cells = lambda line: [c.strip(" *_\t") for c in line.strip().strip("|").split("|")]
    begin, end = m.string.rfind("\n", 0, m.start()) + 1, m.string.find("\n", m.end())
    row, above = m.string[begin:end if end >= 0 else None], m.string[:begin].split("\n")[:-1]
    if not row.lstrip().startswith("|"): return None
    while len(above) > 1 and above[-2].lstrip().startswith("|"): above.pop()
    head = [re.fullmatch(r"(?:page|pg\.?|p\.)(?:\s*(?:no\.?|number|#))?s?", c, re.I) is not None for c in cells(above[-1])] if above else []
    return cells(row)[head.index(True)] if True in head and len(cells(row)) == len(head) else None


def check_answer(answer: str, source: Source, least: int = 4) -> list[Check]:
    """Checks every quotation in a piece of writing. Shorter ones are skipped: they're names for things, not evidence."""
    answer, claims = _json_claims(answer)
    answer = re.sub(r"<(blockquote|q|quote)\b[^>]*?\bpage(?:_?(?:no|number))?\s*=\s*[\"']?(\d+(?:\s*[-–]\s*\d+)?)[^>]*>(.*?)</\1>", r"“\3” (page \2)", answer, flags=re.I | re.S)      # <quote page="2">
    answer = unescape(re.sub(r"<(/?)(?:blockquote|q|quote)\b[^>]*>", lambda m: "”" if m[1] else "“", answer, flags=re.I))      # &quot; is a quote mark
    answer = re.sub(r"(?<!`)``(?!`)([^`\n]{8,}?)''", r"“\1”", answer.translate({ord("‹"): "«", ord("›"): "»", ord("「"): "“", ord("」"): "”", ord("『"): "“", ord("』"): "”", ord("＂"): '"', ord("❝"): "“", ord("❞"): "”"}))      # LaTeX writes ``...''
    answer = re.sub(rf"\b(page )({'|'.join(_ONES[1:])})\b", lambda m: m[1] + NUMBER[m[2].lower()], answer, flags=re.I)      # (page one)
    answer = _mark_unmarked(answer, least)
    marks = _quotations(answer)
    found = [(m.start(), m["text"], _page_of(m, (_later(last) or last).end() if last else 0)) for last, m in zip([None] + marks, marks)] + list(_block_quotes(answer, least))
    unclosed = _unclosed(answer, marks); starts = {at for at, _, _ in unclosed}
    found = claims + [(at, *_page_inside(q, page, source)) for at, q, page in found + unclosed]
    done = [(at, check(q, source, page, least)) for at, q, page in sorted(found, key=lambda x: x[0])]
    return [replace(c, differences=c.differences + ["note: it has no closing quote mark, so everything up to the end of the paragraph was checked"]) if at in starts else c for at, c in done if c.verdict != TOO_SHORT]


def _unclosed(answer: str, marks: list[re.Match]) -> list[tuple]:
    """A quotation that opens and never closes, because the answer was cut off or the mark was forgotten. It runs to the end of its paragraph."""
    for m in marks: answer = answer[:m.start()] + re.sub(r"[^\n]", " ", m[0]) + answer[m.end():]
    out = []
    for part in re.finditer(r"(?:[^\n]|\n(?!\s*\n))+", answer):
        if re.match(r"\s*(?:>|\|)", part[0]): continue      # block quotes and tables are read on their own
        straight = [i for i, c in enumerate(part[0]) if c == '"']
        at = straight[-1] if len(straight) % 2 and re.match(r"(?:^|[\s(\[*_:—–-])\"\S", part[0][max(0, straight[-1] - 1):]) else -1
        at = max(at, m.start() if (m := re.search("[“„«][^“”„«»]*$", part[0])) else -1)
        if at < 0: continue
        start = part.start() + at; before = BEFORE.search(answer, max(0, start - 90), start)
        out.append((start, part[0][at + 1:].strip(), page_number(before and (before["page"] or before["page_alone"]))))
    return out


def _page_inside(quote: str, page, source: Source) -> tuple:
    """ "The insurer will pay (page 3)": the page is the answer's, unless the source has those words too."""
    m = re.search(rf"\s*[\(\[]{PAGES}[\)\]][\s.,]*$", quote, re.I)
    return (quote[:m.start()], page or page_number(m["page"])) if m and not check(quote, source).ok else (quote, page)


QUOTE_MARK = r"[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?>"      # a block quote can sit in a list: "1. > ..."


def _block_quotes(answer: str, least: int):
    """Markdown block quotes ("> ..."). Each paragraph is one quote. One with a quotation inside it is left to _quotations."""
    for block in re.finditer(rf"(?:^{QUOTE_MARK}[^\n]*(?:\n|\Z))+", answer, re.M):
        lines = [re.sub(rf"^{QUOTE_MARK}[ \t>]*", "", x) for x in block[0].split("\n")]
        lines = ["" if re.match(r"(?:[—–]|--?\s)|\[!", x) else x for x in lines]           # "— Policy, page 3" says who, not what
        said_by = next((m for x in reversed(block[0].split("\n")) if (m := SOURCE_LINE.match(re.sub(r"^[ \t>]*", "", x)))), None) or SOURCE_LINE.match(answer, block.end())
        parts = re.split(r"\n\s*\n", "\n".join(lines).strip())
        for n, text in enumerate(parts, 1):
            page = re.search(rf"\s*[\(\[]?{PAGES}[\)\]]?\.?\s*$", text, re.I)
            given = page or (said_by if n == len(parts) else None)
            quote = re.sub(r"[*_]{1,2}(?=\S)|(?<=\S)[*_]{1,2}", "", text[:page.start()] if page else text).strip()
            inside = any(len(words(m["text"])) >= least for m in _quotations(text))      # shorter ones are defined terms, like "Insured Person"
            if quote and not inside: yield block.start(), quote, page_number(given["page"]) if given else None


def page_number(given) -> int | tuple[int, int] | None:
    """Models write a page as 3, "3", "p. 3" or "3-4". Anything without a number counts as no page given."""
    m = re.search(r"(\d+)(?:\s*(?:[-–—,]|and|&)\s*(\d+))?", str(given)) if given is not None else None
    if not m: return None
    first, last = int(m[1]), int(m[2] or m[1])
    return (first, last) if first < last <= first + 20 else first
