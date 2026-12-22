# HistoryHop

See the [Phase 9 evaluation](docs/evaluation.md) for test commands, results and limitations.

## Daily news dashboard

The home page uses one search bar with **Past 6 Months** and **Entire Search**
scopes. Past 6 Months searches stored PIB/NASA news within the previous six
calendar months. Entire Search searches all supported stored news and invokes
the existing historical retrieval engine internally. Search across headlines,
descriptions, topics, publishers and keywords. Combine a source with a category
or select **Clear filters**. **Show more stories** reveals the next nine.
**Read story** opens the original link. **Explore History** on a card uses
Entire Search for that story's suggested topic. Missing dates remain labelled.

The visible dashboard checks the scheduler every minute and reads newer
snapshots after a scheduled run. **Refresh news** requests a manual collection.

## Saved headlines and timelines

FastAPI creates a local SQLite database at `.historyhop/historyhop.sqlite3`
on startup, including when the scheduler is disabled. Set `HISTORYHOP_DATA_DIR`
to use another writable directory. No database server or extra Python package
is needed. Keep this directory on a writable, persistent local disk. The archive
includes search topics and evidence, so treat the
database as private. The project excludes this directory from Git and Docker
builds. Back up the database with SQLite's backup API or stop the app before
copying the directory, including any SQLite sidecar files.

The unified search uses the saved archive, including stories that have left
the live feeds. The API provides the same archive through
`GET /api/news/archive?category=Science&limit=50&offset=0`. Category is optional.
The archive returns each article's latest revision, ordered by most recent
collection and feed position. The maximum page size is 100.

Both history endpoints reuse successful timelines for 24 hours by normalized
topic and configured provider/model. An edited topic can have a different
timeline. Results include `timeline_id`, `generated_at` and `cached`. Send
`{"topic":"Apollo 11","refresh":true}` to request fresh research. Empty,
failed and fallback attempts are recorded separately and do not become cache
entries. The archive preserves older revisions and expired timelines.

Each actual web or scheduled collection records the time, trigger, status,
source errors and ordered article revisions. Repeated reads of the in-memory
cache do not create collection records. Identical revisions and identical
event records with their citations are shared by reference. A failed
collection can restore the last nonempty snapshot after a restart.

## Scheduled collection and manual refresh

Run `python -m uvicorn webapp:app --host 127.0.0.1 --port 8500`. FastAPI
starts a background collector immediately and waits 60 minutes after each
completed run by default. The server must stay running and the computer must
stay awake. No separate notifier command or scheduling package is needed.

Set these optional values in .env and restart the server to apply them.

| Setting | Default | Meaning |
| --- | --- | --- |
| HISTORYHOP_DATA_DIR | `.historyhop` beside the app | Writable directory for SQLite archive and scheduler lock |
| HISTORYHOP_AUTO_REFRESH | true | Set false to use only on-demand collection |
| HISTORYHOP_REFRESH_MINUTES | 60 | Positive whole minutes between scheduled runs |
| HISTORYHOP_NOTIFICATIONS | false | Enable scheduled webhook digests only when explicitly configured |
| AGENTSCOUT_WEBHOOK_URL | empty | Private destination for optional digests |
| AGENTSCOUT_WEBHOOK_TOKEN | empty | Optional bearer token for the destination |

Open the headline picker to read the current snapshot. Reopen it to see
updates. **Refresh headlines** and POST `/api/news/refresh` bypass the usual
five-minute read cache. Manual requests within 30 seconds share one result.
Manual refreshes never trigger delivery. GET `/api/news/status` shows the
local scheduler state, interval, last start, next run (UTC) and notification
outcome. Check Uvicorn logs for collection times, counts and failed sources.

When all feeds fail, the app labels the last usable snapshot stale or returns
503 if none exists. A scheduled outage retries in five minutes or the configured
interval, whichever is shorter. Reads can retry failed feeds after a minute.
The process lock in .historyhop prevents duplicate schedulers sharing one
directory. Use a single server worker for consistent in-memory snapshots.
Separate hosts or independent filesystems need an external coordinator.

The first nonempty scheduled batch with delivery enabled establishes a
baseline without sending historical items. Later scheduled runs send one
digest of newly seen article IDs. SQLite records baseline IDs, source aliases,
failed attempts and confirmed deliveries. The first enabled notification
check imports a previous `.historyhop/notifications.json` ledger if present
and the new ledger is empty. It leaves the JSON file intact. Failed items are
retried if still present next cycle. If the receiver
accepts a webhook but the acknowledgement or ledger write fails, it may
receive a repeat. Receivers should also deduplicate by story ID. Preserve
the directory on persistent storage. The original seen_stories.json and
standalone sample scheduler remain separate.

## Unified search

Enter a topic, keyword, event or person in the common search bar. Choose
**Past 6 Months** for recent and archived news, or **Entire Search** for all
supported stored news plus internal historical retrieval. The API uses
`POST /api/search` with `{"query":"Artificial Intelligence","scope":"all"}`.
Use `scope:"recent"` for the previous six calendar months. Category, source,
limit and offset are optional.

The story link is context for the search. Historical events have their own
source links. If a search finds no supported events, try a subject or place
from the article. A gap can remain when the sources lack evidence.

The existing `POST /api/history` and article-history routes remain available
for compatibility. Listing headlines never triggers timeline generation.

## Timeline and chat modes

Leave all provider keys unset for local processing. Both modes search Wikipedia,
rank documents, check evidence and dates, merge duplicates,
look for gaps of at least 15 years and search up to two more rounds. Gap
refinement only adds events within the periods being investigated. Cached
MiniLM weights enable semantic scoring. Keyword and temporal scoring and
exact event matching work without the model.

| Mode | Timeline | Chat |
| --- | --- | --- |
| Local | Extracts dated sentences from source text | Wikipedia, saved summaries, arithmetic and current timeline |
| Enhanced | Gemini or Groq proposes events with quotations for validation | Open-ended chat with recent turns and timeline context |

Local processing still needs internet for new research. A small set of saved
topics works during outages. Other topics may return HTTP 503 when the source
fails or an empty list when searches find no supported events. Candidate dates
and relevance can be wrong. Check the linked evidence.

For Gemini, set GOOGLE_API_KEY or GEMINI_API_KEY in the server environment or
local .env and optionally GEMINI_MODEL. Groq takes priority if both are set.
Restart after changes. Enhanced mode sends the topic and retrieved excerpts
to the configured provider for extraction. The separate ADK agent still needs
its own provider setup. No new models or dependencies are required.

GET /health and GET /api/chat show configuration only. The provider checks
credentials on actual use. Read POST /api/history's method and POST /api/chat's
mode for the result. A fallback_reason may indicate authentication, rate_limit,
timeout, network, missing_sdk, invalid_response or another provider failure.
On failure the timeline reuses retrieved evidence locally for the rest of the
request. The next request may try the provider again.

## Live news (Phase 2)

Start the web app using the instructions below. Open `/api/news` for JSON or
`/api/news?category=Science` for a case-sensitive category filter. Run
`python -B news_fetcher.py` for a single uncached collection. No key or new
dependency is required. The sample briefing remains separate.

The API collects RSS entries from [PIB India](https://www.pib.gov.in/ViewRss.aspx?lang=1&reg=3)
and [NASA](https://www.nasa.gov/feed/). Retain source names and links.
See [PIB reuse conditions](https://www.pib.gov.in/content/542_2_CopyrightPolicy.aspx?lang=13&reg=22)
and [NASA guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/).
Third-party content may require separate permission.

A feed snapshot can
include older news. Missing publication times remain null and sort last.
HN times refer to submissions. Coverage varies by feed. Check errors for partial outages.
Run all tests with `python -B -m unittest -q`. Storage tests use temporary directories.

## Deployment preparation (Phase 10)

The included `render.yaml` Blueprint installs the lightweight web requirements,
starts Uvicorn, checks `/health`, and mounts a one-gigabyte persistent disk at
`/var/data`. It sets `HISTORYHOP_DATA_DIR=/var/data`, so timeline and headline
data survives deploys and restarts. Supply `GROQ_API_KEY` through Render's
environment settings if enhanced provider mode is wanted. The scheduler and
notifications remain enabled/disabled by the documented environment settings.

The Dockerfile also uses `/app/.historyhop` as a configurable data directory,
declares it as a volume and adds a container health check. For persistent Docker
data, mount a named volume at `/app/.historyhop`; an anonymous volume is not
durable across a fresh container replacement.

Before a public deployment, verify `/health`, `POST /api/history`, the current
headline snapshot, a restart that preserves the SQLite archive, and provider
configuration without sending confidential topics. The app has no
authentication or per-user quota. Restrict access or set usage limits before
sharing a provider-backed instance publicly.

### Article preprocessing (Phase 3)

The API includes a suggested headline phrase in `topic`, ranked `keywords` and
source links in `references`. Categories use headline and description signals
with a feed default. Topics and labels are English-language heuristics.
Dates with a timezone are converted to UTC. URL fingerprints ignore common
tracking parameters while the article link retains the original URL.

Duplicates are grouped within one collection. The newest dated entry leads
each group. The response field `deduplication` reports `semantic` when the
existing local MiniLM model encoded the headlines, otherwise `lexical`.
The full requirements include sentence-transformers. The lightweight web
install can run without it. Loading cached weights may delay the first request.
No model download or remote AI key is required.

Explore a topic and generate a chronological timeline with citations. Historical research uses Wikipedia searches.

Install the web app with `python -m pip install -r requirements-web.txt`. Run `python -m uvicorn webapp:app --host 127.0.0.1 --port 8500` and open http://127.0.0.1:8500.

Set `GROQ_API_KEY` in the local .env file and restart the process to enable Groq. See .env.example for the optional model setting. Groq takes priority over GOOGLE_API_KEY or GEMINI_API_KEY. Keep secrets out of source control. See [the implementation report](docs/report.md) for tests, deployment and screenshots.

POST /api/history accepts a JSON object with a topic string of up to 300 characters.

