"""quoteproof ANSWER --source DOCUMENT: check that every quote in an answer is really in the document.

ANSWER is text, or a JSON list of {"claim": ..., "quote": ..., "page": ...}. With JSON, --keep writes only the claims that passed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import Source, check, check_answer
from .check import TOO_SHORT, page_number
from .source import read_text


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(prog="quoteproof", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("answer"); a.add_argument("--source", required=True, help="a .txt, .md or .pdf file")
    a.add_argument("--keep", metavar="FILE", help="write the claims that passed (JSON answers only)")
    o = a.parse_args(argv)
    for f in (o.answer, o.source):
        if not Path(f).is_file(): print(f"quoteproof: no such file: {f}", file=sys.stderr); return 2
    if o.keep and not o.answer.endswith(".json"): print("quoteproof: --keep needs an answer saved as a .json file", file=sys.stderr); return 2
    try: source, text, claims = Source.from_file(o.source), read_text(o.answer), None
    except ValueError as e: print(f"quoteproof: {e}", file=sys.stderr); return 2
    if not source.words: print(f"quoteproof: {o.source} has no text in it. A scanned PDF needs text recognition first.", file=sys.stderr); return 2
    if o.answer.endswith(".json"):
        try: claims = json.loads(text)
        except json.JSONDecodeError as e: print(f"quoteproof: {o.answer} isn't valid JSON: {e}", file=sys.stderr); return 2
        if not isinstance(claims, list) or not all(isinstance(c, dict) for c in claims): print(f'quoteproof: {o.answer} must be a list like [{{"claim": ..., "quote": ..., "page": ...}}]', file=sys.stderr); return 2
        results = [check(str(c.get("quote") or ""), source, page_number(c.get("page"))) for c in claims]
    else: results = check_answer(text, source)
    for r in results:
        print(f"{'ok  ' if r.ok else 'BAD '} {r.verdict}{f' on page {r.page}' if r.page else ''}: {r.quote}")
        for d in r.differences: print(f"       {d}")
        if not r.ok:
            if r.source_text: print(f"       source: {r.source_text}")
            if r.verdict == TOO_SHORT: print("       fewer than 4 words doesn't prove anything")
    bad = sum(not r.ok for r in results); print(f"\n{len(results)} {'quote' if len(results) == 1 else 'quotes'} checked, {bad} bad.")
    if not results: print("Nothing was checked: the answer has no quotes of 4 words or more.", file=sys.stderr)
    if o.keep:
        try: Path(o.keep).write_text(json.dumps([c for c, r in zip(claims, results) if r.ok], indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError as e: print(f"quoteproof: can't write {o.keep}: {e.strerror}", file=sys.stderr); return 2
    return int(bad > 0)


if __name__ == "__main__":
    raise SystemExit(main())
