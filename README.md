# quotecheck

[![tests](https://github.com/adityatandon14/quotecheck/actions/workflows/test.yml/badge.svg)](https://github.com/adityatandon14/quotecheck/actions/workflows/test.yml)

**The AI says you have 60 days to claim. It gives you the quote and the page number. The policy says 30.**

![quotecheck finds 60 where the policy says 30, and a "not" hidden behind three dots](docs/demo.svg)

Would you have opened the document? A quote with a page number looks like proof.

quotecheck opens it for you. It compares every quote with the document, word by word, and tells you what changed. There's no AI in it, so it can't be talked into a wrong answer.

**I altered 772 quotes to change what they mean. Fuzzy matching, a common way to check, let 573 through. quotecheck lets none through.** (The first run let one through. [Here's how the test was done](#why-not-just-search-the-text-or-use-fuzzy-matching).)

**[Think you can beat it?](#beat-it)**

[Try it](#try-it) · [Use it in your code](#in-your-code) · [The test](#why-not-just-search-the-text-or-use-fuzzy-matching) · [Limits](#what-it-cant-do)

## Try it

```
git clone https://github.com/adityatandon14/quotecheck && cd quotecheck
python -m quotecheck example/answer.md --source example/policy.txt
```

```
BAD  changed on page 1: a member must report a claim within 60 days of returning home
       number: quote says "60", source says "30"
       source: A member must report a claim within 30 days of returning home
ok   found on page 1: the insurer shall not refuse a claim only because it was reported late
       note: the sentence goes on "unless the delay made the loss"
BAD  misleading cut on page 1: the insurer shall ... refuse a claim only because it was reported late
       the part left out contains "not"
       source: The insurer shall not refuse a claim only because it was reported late
BAD  wrong page on page 2: Medical bills abroad are covered up to $250,000
       answer says page 1, the quote is on page 2
       source: Medical bills abroad are covered up to $250,000
BAD  not in source: members may appeal to an independent reviewer free of charge

5 quotes checked, 4 bad.
```

To use it on your own files: `pip install git+https://github.com/adityatandon14/quotecheck`, then `quotecheck answer.md --source policy.txt`.

No dependencies for text files. PDFs need `pip install pypdf`. It exits with 1 if any quote is bad, so it can stop a build or a pipeline.

## Beat it

Write a quote that isn't what the document says but still gets an `ok`. Change a number, lose a "not", stitch two sentences together, hide something behind "...". Put it in `example/answer.md` and run the command above.

If one gets through with no warning, [send it to me](https://github.com/adityatandon14/quotecheck/issues/new?template=beat-it.yml). It becomes a test, with your name on it.

The harder one, which I haven't solved: a real quote that doesn't support the claim beside it. How do you catch that without asking another AI to judge?

## In your code

Ask the model for a quote with every claim, then keep only the claims whose quote is real:

```python
from quotecheck import Source, check

source = Source.from_file("policy.pdf")
claims = [c for c in model_answer if check(c["quote"], source, page=c["page"]).ok]
```

## Why not just search the text, or use fuzzy matching?

Both fail, in opposite directions. The test prints NIST's digital identity rules to PDF, takes real sentences, and alters them in ways that change the meaning. It also makes honest versions: curly quotes, parts of sentences, a harmless "...". All three methods see the same quotes.

| False quotes let through | plain search | fuzzy 90% | quotecheck |
|---|---|---|---|
| changed a number | 0 of 32 | 32 of 32 | 0 of 32 |
| dropped "not" | 0 of 76 | 76 of 76 | 0 of 76 |
| added "not" | 0 of 200 | 200 of 200 | 0 of 200 |
| swapped a key word | 0 of 200 | 199 of 200 | 0 of 200 |
| joined two sentences | 0 of 200 | 2 of 200 | 0 of 200 |
| hid "not" behind "..." | 0 of 64 | 64 of 64 | 0 of 64 |
| **all** | **0 of 772** | **573 of 772** | **0 of 772** |

| Honest quotes thrown out | plain search | fuzzy 90% | quotecheck |
|---|---|---|---|
| **all** | **726 of 1000** | **200 of 1000** | **4 of 1000** |

Plain search breaks on PDF layout: a word split across two lines no longer matches. Fuzzy matching sees "SHALL" and "SHALL NOT" as almost the same sentence.

<details>
<summary><b>How the test was done, and the four honest quotes it throws out</b></summary>

These two documents weren't used while writing the code. On the first run, 1 of the 772 false quotes got through: it stopped one word before "not". quotecheck now catches that, and the table shows the result after the fix. Two honest quotes were thrown out because they skipped a list label such as "a."; that's fixed too, so these documents are no longer unseen. The four thrown out now are counted as honest by the script, but each uses "..." to join parts of two different sentences. quotecheck rejects that on purpose. `python bench/run.py` repeats it.

</details>


## What counts as the same

Layout is ignored and meaning is kept. A line break doesn't matter. A missing "not" does.

<details>
<summary><b>The full list</b></summary>

| Ignored | Kept |
|---|---|
| line breaks, and words split across lines | every digit, minus sign and decimal point |
| capitals, curly quotes, punctuation | %, $, ₹, €, <, > |
| "can't", "cannot" and "can not" | |
| "percent" and "%", "Rs" and "₹", "U.S." and "US", "and" and "&", "$5m", "$5 million" and "$5,000,000", "$500" and "500 dollars", "10 lakh" and "10,00,000" | fractions: 1/3 isn't 1-3 |
| "policy holder" and "policyholder" | |
| "one hundred and eighty", "180" and "thirty (30)", "30"; "31st March" and "31 March"; "1st" and "first"; "5 pm" and "5:00 pm" | a rating of A+ isn't an A, and B- isn't a B; 18+ isn't 18, and ~5% isn't 5% |
| a list label left out of a quote, such as (a) | |
| page headers and footers | "not", "must", "may", "only" |
| commas in big numbers | powers: 10² isn't 102 |

</details>

<details>
<summary><b>What it does with "...", half amounts and dropped conditions</b></summary>

A "..." is fine if it hides something harmless. If it hides a "not", or joins the start of one sentence to the middle of another, the quote fails. Running two sentences together without the full stop, such as "will not pay dental care" from "will not pay. Dental care is covered", fails too. So does a quote that stops just before a "not" or a "no", or starts just after a "not", even when it's an item in a "shall not:" list. A list heading followed by one of its items passes, such as "We will not pay for cosmetic surgery". An item from a "We will not pay for:" or "Exclusions:" list passes with a warning that names the list. A quote that stops inside an amount fails, such as "$5" from "$5 million", "30" from "30 to 60" or "5" from "5:30 pm". If the sentence is a question, starts with "if", "unless", "when" or "where", goes on with a condition such as "only if", "up to", "after", "without", "to the extent" or "excluding", is followed by "However, ...", has a "no" a few words earlier, or has an "if" just before the quote, the quote passes with a warning. So does one that leaves out a word such as "prohibited", "refuses" or "excludes", or a limit such as "at least", "other than" or "limited to", one that stops before a unit or a year, such as "5" from "5 mg" or "3 March" from "3 March 2026", and one that follows "alleges", "claimed that" or "it is a myth that".

</details>

## What it can't do

- It checks that a quote is real. It can't tell whether the quote supports the claim next to it.
- In a text answer, it checks what is marked as a quote: quote marks, a block quote, text after "Quote:" or a table column headed "Quote". Words copied without any of those aren't checked.
- It can't read scanned PDFs without text recognition.
- The altered quotes were made by a script. Real AI mistakes may come in other shapes.
- Tables can come out of a PDF in an odd order.
- "1,500" and "one thousand five hundred" count as different. Numbers in words are read up to 999.
- It's been tested on English only. In other languages a changed word still fails, but it doesn't know their words for "not", so a "..." can hide one.

The test documents are from [NIST SP 800-63-3](https://github.com/usnistgov/800-63-3), republished courtesy of the National Institute of Standards and Technology.

MIT licence.
