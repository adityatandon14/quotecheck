# quotecheck

[![tests](https://github.com/adityatandon14/quotecheck/actions/workflows/test.yml/badge.svg)](https://github.com/adityatandon14/quotecheck/actions/workflows/test.yml)

Checks that every quote in an AI answer really appears in the source document.

[![The document says 30 days and the AI's quote says 60. Fuzzy matching believes the quote because it's 98% alike. quotecheck catches it](docs/example.png)](https://adityatandon14.github.io/quotecheck/)

**[Live demo](https://adityatandon14.github.io/quotecheck/)**, in your browser. Nothing you paste leaves it.

An AI reads a policy and says you have 60 days to claim, with a quote and a page number. The policy says 30. The quote looks like proof, so nobody opens the document. quotecheck does, and it says exactly what was changed. It doesn't use AI, so it gives the same result every time.

## Results

I altered 772 real quotes to change what they mean, and kept 1,000 honest ones.

| | False quotes believed | Honest quotes rejected |
|---|---|---|
| Plain text search | 0 of 772 | 726 of 1,000 |
| Fuzzy matching at 90% | 573 of 772 | 200 of 1,000 |
| **quotecheck** | **0 of 772** | **4 of 1,000** |

On the first run one false quote got through. That's fixed, and the table shows the result after the fix. [How the test was done](docs/test.md)

## Use it

```
pip install git+https://github.com/adityatandon14/quotecheck
```

Ask the model for a quote with every claim, then keep only the claims whose quote is real:

```python
from quotecheck import Source, check

source = Source.from_file("policy.pdf")
claims = [c for c in model_answer if check(c["quote"], source, page=c["page"]).ok]
```

Or check a whole answer from the command line:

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

It exits with 1 if any quote is bad, so it can stop a build. Text files need nothing else. PDFs need `pip install pypdf`. The `quotecheck` on PyPI is a different project with the same name.

## What counts as the same

Line breaks, capitals, curly quotes and page headers are ignored. Numbers, units and words such as "not", "must" and "only" have to match. A "..." may hide something harmless, but not a "not". [All the rules](docs/rules.md)

## What it can't do

- It checks that a quote is real. It can't tell whether the quote supports the claim next to it.
- In a text answer, it checks what is marked as a quote: quote marks, a block quote, text after "Quote:" or a table column headed "Quote". Words copied without any of those aren't checked.
- It can't read scanned PDFs without text recognition.
- The altered quotes were made by a script. Real AI mistakes may come in other shapes.
- Tables can come out of a PDF in an odd order.
- "1,500" and "one thousand five hundred" count as different. Numbers in words are read up to 999.
- It's been tested on English only. In other languages a changed word still fails, but it doesn't know their words for "not", so a "..." can hide one.

The test documents are from [NIST SP 800-63-3](https://github.com/usnistgov/800-63-3), republished courtesy of the National Institute of Standards and Technology.

Problems I haven't solved are in the [issues](https://github.com/adityatandon14/quotecheck/issues).

MIT licence.
