# HistoryHop

## Objective

HistoryHop helps readers explore a topic in chronological order and inspect the passages behind each date. It automates the first pass through articles while keeping the original sources accessible for review.

## Architecture

The browser submits a topic to FastAPI. The history pipeline retrieves documents, ranks them, extracts candidate events, checks the supporting text and year, removes duplicates and orders events by date. AgentScout can summarize the visible timeline and answer follow-up questions.

| Component | Role |
| --- | --- |
| webapp.py and web/ | Serve the search, timeline and chat interface |
| news_sources.py | Query Wikipedia |
| history_retrieval.py | Rank by topic and time signals, with optional local MiniLM embeddings |
| ai_provider.py and history_ai.py | Select a provider and request structured events |
| history_validation.py | Check evidence, dates, completeness and grounding |
| history_pipeline.py | Coordinate retrieval, gap searches and fallback modes |
| agent_chat.py | Send chat context to the configured provider or use reference mode |

With a key, the AI pipeline searches multiple queries and can run two additional rounds for intervals of at least 15 years. Groq receives up to three excerpts of 3,200 characters each per extraction call. The app checks proposed evidence against the original input. The lightweight web installation uses keyword and temporal ranking. Semantic ranking requires sentence-transformers and a locally cached all-MiniLM-L6-v2 model.

Without usable AI output, HistoryHop looks for Wikipedia sentences with one distinct year from 1000 through the current year. It shows up to 40 events. Six topics have curated summaries for cases where no usable passages are available. Reference chat can summarize visible events, calculate simple expressions and look up topics.

## API

| Request | Purpose |
| --- | --- |
| GET /health | Check server readiness and configured provider. This does not test authentication. |
| POST /api/history | Send `{"topic":"Artificial Intelligence"}` and inspect method, timeline and remaining_gap_count. |
| GET /api/chat | Check chat configuration. |
| POST /api/chat | Send `{"question":"What is gravity?"}` with optional history and timeline. Inspect mode and answer. |
| GET /docs | Open interactive API documentation. |

## Verification

Run `python -m unittest test_history` for eight tests covering input, outages, source extraction, empty results, simulated Gemini and Groq responses, provider timeouts and independent source failures. With Edge installed, install Playwright using `python -m pip install playwright` and run `python browser_check.py` against localhost on port 8500. This refreshes the screenshots and checks for browser errors and horizontal overflow at 390 pixels.

The local search returned 23 events for Artificial Intelligence, 28 for Apollo 11 and 40 each for Industrial Revolution and World War II. All used source text. Counts can change as articles are edited. Provider responses in the automated suite are simulated. To confirm live Groq access after configuration, verify that the timeline method and chat mode both read Groq.

![Search page](home.png)

![Timeline generated from source text](timeline.png)

![AgentScout reference chat](chat.png)

## Deployment

Connect a repository containing the web files and render.yaml to Render as a Blueprint. The Blueprint installs requirements-web.txt, listens on the assigned port, exposes /health and mounts a persistent disk at /var/data. Set HISTORYHOP_DATA_DIR to that mount and supply GROQ_API_KEY through the host's environment settings if enhanced mode is wanted. The Dockerfile provides an alternative build with /app/.historyhop as a volume and a container health check.

After deployment, confirm the live health response, timeline method and chat mode. Restart the service and verify that the headline archive and timeline cache remain available from the persistent data directory.

The app has no user authentication or per-user quota. Restrict access or set usage limits before sharing a provider-backed instance publicly. Topics go to external search services. AI requests include document excerpts or recent chat and timeline context. Avoid submitting confidential data.

## Interpretation

Date and quotation checks cannot establish historical significance. An Apollo 11 search included an 1865 novel that inspired the spacecraft name. Readers should check citations before treating background dates as milestones. Short excerpts, absent years and provider limits can also cause omissions.

## Integration references

The implementation uses the [Groq chat API](https://console.groq.com/docs/api-reference) and [Llama 3.3 70B](https://console.groq.com/docs/model/llama-3.3-70b-versatile) by default for Groq.
