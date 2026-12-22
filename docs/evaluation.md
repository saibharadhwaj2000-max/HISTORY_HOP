# History Hop evaluation · 21 December 2026

## Functional results

All 43 unittest cases passed. The new integration case simulates a failed
feed and duplicate RSS links, then checks that selecting the
one remaining article starts research. A second search fills a 20-year gap.
After reopening the app, SQLite serves the ordered, cited events without a
further source call.

Headless Edge passed a separate dashboard check at desktop and mobile widths.
Controlled responses cover pagination, source and category filters, multiword
search, article selection, chronology, year filtering, reset, and keeping
headlines visible after a failed refresh. This test caught a search delimiter
bug that split words on the letter s. It passed after the fix.

## Small synthetic diagnostic

| Measure | Result |
| --- | --- |
| Top-ranked target with lightweight ranking | 4 of 6 |
| Top-ranked target with local MiniLM hybrid ranking | 6 of 6 |
| Correct headline category | 16 of 20 |
| Event precision before replica filter | 3 of 4 |
| Event precision after replica filter | 3 of 3 |
| Event recall before and after | 3 of 4 |

Each query has one target in a shared six-document pool. No result counts as
a miss. The two paraphrases use lunar exploration and train transport. The
lightweight filter drops documents with little literal overlap. Hybrid ranking
uses a different candidate filter as well as embeddings, so this comparison
cannot isolate the effect of embeddings alone.

The classifier saw two headlines per category with empty descriptions and a
fixed National default. One sports, health, politics and international headline
each fell back to National. Real source defaults and descriptions vary.

The event test compares exact sentence and year pairs after extraction and
validation on nine passages. A replica's original year was incorrectly accepted.
The revised filter rejects that case. A short dated sentence still falls below
the length thresholds. The post-fix measurement reuses the development set.
These small examples are regression checks and cannot establish production
accuracy, factual correctness or generalisation. A separate independently
labelled news corpus is needed for those claims.

## Reproduce

Run from the project directory. The semantic option requires cached MiniLM
weights. The browser command requires Playwright, Edge and a running app.
Use the actual local URL if the port differs.

```powershell
python -B -m unittest -q
python -B evaluate_history.py --semantic
python -B browser_check.py --dashboard http://127.0.0.1:8505/
```

Provider responses and webhook delivery were mocked. This evaluation does
not verify live paid services, external delivery or long-running uptime.
