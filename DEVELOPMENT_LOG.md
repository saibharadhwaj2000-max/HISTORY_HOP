# History Hop development log

## 2026-12-21 — Phase 2

Inspected scout.py, webapp.py, news_sources.py, history_retrieval.py, README.md
and requirements files. Preserved sample briefings, historical processing,
chat, scheduling hooks and the existing interface.

- Added news_fetcher.py for concurrent keyless HN Search, PIB India and NASA
  collection, source attribution, stable IDs, title labels, timeouts, bounded
  retries and per-worker caching. Reused URL normalization and tokenization.
- Added GET /api/news in webapp.py and documented usage in README.md.
- Created test_news.py and this log. No dependency changes.

Read-only HTTPX probes needed network permission after Windows error 10013.
Used ASCII-safe diagnostics after a console encoding error. PIB region 1
returned no items and an automatic redirect changed languages. Specifying
region 3 explicitly returned English titles without publication dates.
Deferred BBC and Google News pending suitable reuse terms.

Ran `python -B -m unittest -q test_history test_news` with 13 passing tests.
Live FastAPI TestClient GET /api/news returned 200 with 30 HN, 19 PIB and 10
NASA records. The older server on 8500 returned 404 for this new route.
Started `python -B -m uvicorn webapp:app --host 127.0.0.1 --port 8501`
and confirmed 59 records via Invoke-RestMethod. No notifications sent.

Pending Phase 3 preprocessing, semantic deduplication and topic extraction.
Later phases cover timeline integration, scheduling, storage and dashboard.

## 2026-12-21 — Phase 3

Inspected news_fetcher.py, test_news.py and the existing retrieval helpers.
Created news_processor.py and integrated it into news_fetcher.py to clean
text, normalize dates and article identities, rank keywords, select topics,
score categories and group duplicates with their source links. Preserved
the existing API filters, cache, sample briefing and historical pipeline.
Updated README.md and test_news.py. No dependency changes.

- Verified history_retrieval.get_model() with Python -B. Initial loading
  was slow but the cached SentenceTransformer loaded successfully.
- Ran `python -B -m unittest -q test_history test_news` twice. All 17 passed
  including mocked similarity and encoder failure tests.
- Ran `python -B -m uvicorn webapp:app --host 127.0.0.1 --port 8502` and
  checked GET /api/news using Invoke-RestMethod. Refined category weights
  and phrase boundaries, restarted the preview and confirmed 59 articles,
  semantic mode, no source errors and no missing topics or references.

Pending Phase 4 provider fallback work. Evaluate topic and duplicate accuracy
on labelled articles before treating predictions as authoritative.

## 2026-12-21 — Phase 4

Inspected webapp.py, web/scout.js, the modules below and the existing test
fixtures. No new files, packages or model downloads.

- Changed ai_provider.py, agent_chat.py, history_ai.py and __init__.py to
  check key configuration, defer Google imports and report safe fallback
  reasons. Retained Groq priority, Gemini, ADK access and reference chat.
- Updated news_sources.py and history_retrieval.py to preserve successful
  searches and distinguish outages. Updated history_pipeline.py and
  history_validation.py to run the same retrieval and gap search locally,
  reuse evidence after provider errors and tolerate model encoding failures.
- Updated history_events.py to reduce incidental dates and retain name
  initials. Updated web/index.html and README.md to explain the active mode.
- Updated test_history.py to mock shared retrieval and exercise fallback,
  timeouts, status codes, gap filling, source outages and sentence splitting.

Ran python -B -m unittest -q test_history test_news (24 passing). Used
in-memory compile checks and a Python -B smoke test blocking Google and
sentence_transformers imports with fixture sources. Local extraction passed.
Gemini and Groq service responses were simulated. Live credentials untested.

Started python -B -m uvicorn webapp:app --host 127.0.0.1 --port 8503 with
provider keys cleared. Invoke-RestMethod against /health and /api/history
confirmed keyless processing. Initial Apollo 11 run returned 59 candidates
including incidental years. Restricted gap additions and tightened relevance
and date filtering. The second run returned 25 cited candidates with one
unresolved gap. Noticed a split after a middle initial and added a fix.
Final live retest returned 30 candidates, all cited, with the Kennedy sentence
intact, one refinement round and one unresolved gap.

## 2026-12-21 — Phase 5

Inspected the news collector and processor, webapp.py, history_pipeline.py,
web/index.html, browser_check.py and existing tests. Kept standalone topic
search, chat, briefings, AI fallback and the shared research pipeline.

- news_processor.py handles headline date prefixes and possessives and
  favours named subjects when suggesting a topic.
- news_fetcher.py retains one previous nonempty snapshot so a feed update
  need not invalidate an open selection. webapp.py resolves an article by
  ID and runs the existing history pipeline only on an explicit POST.
- web/index.html adds a headline selector, editable topic, keyword choices,
  original story link, loading and empty states. README.md documents usage.
- test_news.py adds topic, on-demand retrieval, gap filling, attribution,
  topic override, stale ID and outage coverage. No new dependencies or files.

Ran python -B -m unittest -q test_history test_news (28 passing). Started
python -B -m uvicorn webapp:app --host 127.0.0.1 --port 8504 with provider
keys cleared. Checked GET /api/news via Invoke-RestMethod and ran headless
Edge with Playwright via python -B on the local preview. Loaded 59 headlines
without timeline requests. NASA Dragonfly returned three chronological,
cited candidates. Quantum Communications returned zero supported dates.
Checked editable keyword choices, reset, original link, year filtering,
390px layout and clearing article context on a mocked manual search. No
browser script errors. Source coverage and heuristic topic quality vary.
Pending Phase 6 scheduling, Phase 7 persistence and Phase 8 dashboard.

## 2026-12-21 — Phase 6

Inspected scheduler_api.py, delivery.py, scout.py, news_fetcher.py, webapp.py,
web/index.html, test_news.py, seen_stories.json and environment templates.
The previous notifier source was missing. Its compiled artifacts and existing
seen-story records were left untouched.

- Created auto_notifier.py with an interruptible timer, OS file lock, outage
  retry and optional scheduled webhook digests using delivery.send_webhook.
  A separate atomic JSON ledger tracks article IDs and known aliases.
- Connected the timer to FastAPI lifespan in webapp.py and added status and
  manual refresh APIs. Updated news_fetcher.py to share in-flight work, log
  successes and failures and retain labelled stale data on a total outage.
- Updated web/index.html to show collection time, preserve edited topics and
  request live refresh. Updated README.md, .env.example, .gitignore and
  .dockerignore. The .historyhop runtime directory contains the scheduler lock
  and, only with notification delivery configured, the notification ledger.
  No new dependency. The existing sample scheduler, article timelines and
  original briefing remain available.
- Created test_scheduler.py and updated the cache fixture in test_news.py.
  Ran python -B -m unittest -q test_history test_news test_scheduler. All 34
  tests passed. In-memory compilation passed for 23 Python source files.
- Launched python -B -m uvicorn webapp:app --host 127.0.0.1 --port 8505.
  Invoke-RestMethod and Playwright in mobile-sized Edge confirmed 59 articles,
  a newer manual timestamp and retention of the selected topic. A second
  process failed to acquire the active lock as intended. A separate fixture
  scheduler ran twice 60.01 seconds apart and stopped. Mocked webhooks only.
  Windows invalidated the hidden server's inherited stdout, so restarted the
  preview with separate phase6 timestamped access and error logs.

Pending Phase 7 database integration. Single-process snapshots are still
in memory. Notifications remain disabled by default. No real webhook was used.

## 2026-12-21 — Phase 7

Inspected the data directory, legacy seen_stories.json, ignore files, history
pipeline, scheduling, collector, API, interface and test fixtures. There was
no existing database. Preserved the original JSON files, sample briefings,
provider fallback, on-demand timeline processing and scheduled collection.

- Created database.py and .historyhop/historyhop.sqlite3. Added transactional
  collection history, article revisions, source metadata, event records with
  citations, timeline associations, processing outcomes and notification
  history. New records preserve earlier revisions. No package changes.
- Updated news_fetcher.py and auto_notifier.py to persist web and scheduled
  collections, recover saved headlines during outages and read prior
  notification keys without modifying legacy files. No real notifications.
- Updated webapp.py, web/index.html and README.md for saved headlines,
  pagination, persistent lookup and 24-hour topic reuse by provider/model.
  Empty, failed and fallback searches remain retryable. An explicit refresh
  creates a new timeline. Repeated simultaneous queries share one run per
  server process.
- Created test_database.py and adjusted test_scheduler.py for the shared
  store. Ran python -B -m unittest -q with 41 passing tests and compiled 25
  Python files in memory. Simulated failures verified transaction rollback,
  recovery from outages, retry and expiry. Storage tests use temporary files.
- Restarted python -B -m uvicorn webapp:app --host 127.0.0.1 --port 8505
  with separate timestamped phase7 logs. Verified the archive in mobile-sized
  Edge with Playwright, including pages of 50 and 9 items. Generated a live
  NASA Dragonfly timeline. Restarted again and checked via Invoke-RestMethod
  and Edge that timeline 1 retained its timestamp and three cited events.
  SQLite read-only checks found 118 observations from two collections,
  59 distinct articles, 59 revisions, three sources and zero foreign key
  violations. PRAGMA integrity_check returned ok.

Pending Phase 8 dashboard. Storage is local to this installation and requires
a persistent directory when deployed. No changes pushed to GitHub.

## 2026-12-21 — Phase 8

Inspected web/index.html, web/scout.css and the existing news and history
API contracts. Added web/news.js and web/news.css and updated web/index.html
and README.md. The dashboard uses the current FastAPI routes and preserves
standalone search, saved headlines, topic editing, year filters and chat.
Added search, category and source filters, incremental card display, source
links, manual refresh, scheduled update checks and card-to-timeline actions.

Ran a headless Edge Playwright check via python -B against port 8505.
Verified 59 headlines, nine then 18 cards, combined Science and NASA filters,
Dragonfly search and its three cited events, empty results, clearing filters,
manual refresh and 390px layout. No browser script errors. No new dependency.
Phase 9 evaluation and Phase 10 deployment preparation remain pending.

## 2026-12-21 — Phase 9

Inspected retrieval, validation, event extraction, dashboard search and test
fixtures. Added evaluate_history.py and docs/evaluation.md. Updated README.md,
browser_check.py, test_history.py and test_database.py. Corrected multiword
search in web/news.js and excluded replica reference dates in history_events.py.
Kept existing extraction length limits, provider support and storage. No new
packages. Restarted the port 8505 preview with notifications disabled.

Ran python -B -m unittest -q (43 passed), python -B evaluate_history.py
with and without --semantic, and python -B browser_check.py --dashboard
http://127.0.0.1:8505/ (initial multiword failure, passed after correction).
Synthetic top-1 scores were 4/6 lexical and 6/6 hybrid. Category accuracy
was 16/20. Event precision went from 3/4 to 3/3 on the same fixtures with
recall 3/4. See the report for limitations. Phase 10 remains pending.
First-request model loading and live searches can be slow. Relevance is
heuristic. Phase 5 article selection and timeline integration remain pending.

## 2026-12-21 — Phase 10

Inspected the deployment manifests, storage path and runtime environment.
Made the SQLite data directory configurable through HISTORYHOP_DATA_DIR.
The local default remains .historyhop for standalone use.

- Updated render.yaml to use the Python runtime, mount a persistent disk at
  /var/data and point the app at it. Added explicit scheduler and notification
  defaults.
- Updated Dockerfile to use /app/.historyhop as a configurable volume,
  create the directory and check /health from inside the container.
- Added .env.example and README/deployment report guidance for persistent
  data, provider secrets, public access limits and restart verification.
- Added a scheduler test for the data-directory override.

Run `python -B -m unittest -q` for final verification. The deployment
manifests require host-side validation because no Render account or Docker
daemon was used. Confirm the live health response and archive persistence
after a real restart before public launch.

## 2026-12-21 — Phase 11

Removed the Hacker News-specific live feed, historical source, standalone
AgentScout demo route and scripts. The current app now collects PIB India and
NASA RSS headlines and uses Wikipedia for historical research. Updated tests
and documentation to match. Ran `python -B -m unittest -q`; all 44 tests passed.
