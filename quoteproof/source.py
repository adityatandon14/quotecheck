"""A document split into pages, with the repeated headers and footers taken out so quotes can run across a page break."""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from functools import cached_property
from pathlib import Path

from .words import words

_L = r"([a-z]|[ivx]{1,5}|\d{1,2})"
LABEL = re.compile(rf"(?:(?<=[;:.,])|(?<=\band)|(?<=\bor))(?:\s+\({_L}\)|[ \t]*\n\s*{_L}[.)])(?=\s)", re.I)      # (a), (iv), 2. at the start of a list item

BULLET = re.compile(r"^[ \t]*(?:[•▪●◦‣⁃∙·○■□➢➤\uf0b7\uf0a7]|[-–—*](?=\s))[ \t]*(?=\S)", re.M)      # the same, for lists without letters or numbers

CITATION = re.compile(r"(?:(?<=[^\W\d_])|(?<=[.,;:)\"”])[ \t]?)\[\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\]|(?<=[.,;:\"”])[⁰¹²³⁴⁵⁶⁷⁸⁹]+")      # paid.[12] or paid[3, 4] or paid.¹, not "within [30] days"


# **applicant**'s and `machine`-readable: bold or code marks in the middle of a word
IN_WORD = re.compile(r"(?<=[^\W\d_])(?:\*{1,3}|`)(?=['’\-‐‑][^\W\d_])|(?<=[^\W\d_][-‐‑])(?:\*{1,3}|`)(?=[^\W\d_])")


def _shape(line: str) -> str: return re.sub(r"\d+", "#", line.strip().casefold())


def drop_repeats(pages: list[str], depth: int = 3) -> list[str]:
    """Blanks any line near the top or bottom that shows up on most pages, allowing for the page number changing."""
    if len(pages) < 3: return pages
    split, seen = [p.split("\n") for p in pages], Counter()
    def edges(lines):
        full = [i for i, x in enumerate(lines) if x.strip()]
        return set(full[:depth] + full[-depth:])
    for lines in split: seen.update({_shape(lines[i]) for i in edges(lines)})
    for lines in split:
        for i in edges(lines):
            if seen[_shape(lines[i])] >= max(3, len(pages) // 2): lines[i] = " " * len(lines[i])
    return ["\n".join(x) for x in split]


def read_text(path: str | Path) -> str:
    """Text saved by an older Windows program isn't UTF-8. A file that isn't text at all is an error, not a source with odd words in it."""
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"): return data.decode("utf-16", errors="replace")
    if b"\0" in data: raise ValueError(f"{path} isn't a text file. Save it as text or PDF first")
    try: return data.decode("utf-8-sig")
    except UnicodeDecodeError: return data.decode("cp1252", errors="replace")


class Source:
    def __init__(self, pages: list[str] | str, name: str = "source", headers: bool = False):
        given = [pages] if isinstance(pages, str) else list(pages)
        given = [IN_WORD.sub("", p) for p in given]
        self.name, self.pages = name, given if headers else drop_repeats(given)
        self._given = None if self.pages == given else given
        self.text = "\n".join(self.pages)
        self._starts = [0]
        for p in self.pages[:-1]: self._starts.append(self._starts[-1] + len(p) + 1)
        self.words = words(self.text)
        at = {m.start(m.lastindex) for m in LABEL.finditer(self.text)}
        self.labels = {i for i, w in enumerate(self.words) if w.start in at}
        spans = [m.span() for m in CITATION.finditer(self.text)]
        self.citations = {i for i, w in enumerate(self.words) if any(a <= w.start < b for a, b in spans)} if spans else set()
        begins = {m.end() for m in BULLET.finditer(self.text)}
        self.bullets = {i for i, w in enumerate(self.words) if begins & {w.start, w.start - 1}}      # an item can open with a quote mark
        self.line = "\x1f" + "\x1f".join(w.text for w in self.words) + "\x1f"
        self._at, at = [], 0
        for w in self.words: self._at.append(at); at += len(w.text) + 1

    @cached_property
    def with_headers(self) -> "Source | None":
        """The same pages with nothing taken out, or None if nothing was."""
        return Source(self._given, self.name, headers=True) if self._given else None

    def page(self, word: int) -> int: return bisect_right(self._starts, self.words[word].start)

    def find(self, wanted: list[str], start: int = 0) -> int:
        """Index of the first word of the first match at or after `start`, or -1."""
        if not wanted or start >= len(self.words): return -1
        at = self.line.find("\x1f" + "\x1f".join(wanted) + "\x1f", self._at[start])
        return -1 if at < 0 else bisect_right(self._at, at) - 1

    def original(self, first: int, last: int) -> str:
        return re.sub(r"\s+", " ", self.text[self.words[first].start:self.words[last].end]).strip()

    @classmethod
    def from_file(cls, path: str | Path) -> "Source":
        path = Path(path)
        if path.suffix.lower() == ".pdf":
            try: from pypdf import PdfReader
            except ImportError: raise SystemExit("Reading PDFs needs pypdf: pip install pypdf")
            try: return cls([p.extract_text() or "" for p in PdfReader(path).pages], path.name)
            except Exception as e: raise ValueError(f"can't read {path}. It may be damaged or locked with a password ({e})") from e
        return cls(read_text(path).split("\f"), path.name)
