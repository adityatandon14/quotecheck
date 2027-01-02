# The test

The test prints NIST's digital identity rules to PDF, takes real sentences, and alters them in ways that change the meaning. It also makes honest versions: curly quotes, parts of sentences, a harmless "...". All three methods see the same quotes.

| False quotes let through | plain search | fuzzy 90% | quoteproof |
|---|---|---|---|
| changed a number | 0 of 32 | 32 of 32 | 0 of 32 |
| dropped "not" | 0 of 76 | 76 of 76 | 0 of 76 |
| added "not" | 0 of 200 | 200 of 200 | 0 of 200 |
| swapped a key word | 0 of 200 | 199 of 200 | 0 of 200 |
| joined two sentences | 0 of 200 | 2 of 200 | 0 of 200 |
| hid "not" behind "..." | 0 of 64 | 64 of 64 | 0 of 64 |
| **all** | **0 of 772** | **573 of 772** | **0 of 772** |

| Honest quotes thrown out | plain search | fuzzy 90% | quoteproof |
|---|---|---|---|
| **all** | **726 of 1000** | **200 of 1000** | **5 of 1000** |

These two documents weren't used while writing the code. On the first run, 1 of the 772 false quotes got through: it stopped one word before "not". quoteproof now catches that, and the table shows the result after the fix. Two honest quotes were thrown out because they skipped a list label such as "a."; that's fixed too, so these documents are no longer unseen. The five thrown out now are counted as honest by the script, but each uses "..." to join parts of two different sentences. quoteproof rejects that on purpose. It used to miss one of them, because the first sentence ends in a number ("Section 6."). `python bench/run.py` repeats it.

The test documents are from [NIST SP 800-63-3](https://github.com/usnistgov/800-63-3), republished courtesy of the National Institute of Standards and Technology.
