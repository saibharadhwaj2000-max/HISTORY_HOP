# HistoryHop - Current Status

Updated: 21 December 2026

## What the app does now

- Collects recent headlines from PIB India and NASA RSS feeds.
- Displays headlines in a searchable dashboard with category and source filters.
- Lets users select a headline and explore its historical background.
- Generates chronological timelines with dates, source quotations and citations.
- Uses Wikipedia for historical source retrieval.
- Supports local keyword/temporal processing without API keys.
- Supports optional Groq or Gemini enhanced processing.
- Saves headlines, timelines, processing outcomes and source revisions in SQLite.
- Provides cached timelines, archive browsing and pagination.
- Runs an optional scheduled collector and optional webhook notifications.
- Includes a reference chat for timeline summaries and basic questions.

## What was removed

- Hacker News live-feed collection.
- Hacker News historical-source retrieval.
- The separate AgentScout/Hacker News demonstration route and scripts.
- Stale Hacker News compiled demo bytecode.

## Current validation

- Full Python test suite: **44 tests passed**.
- Local server health endpoint: **200 OK**.
- Main page: **200 OK**.
- Current mode: **local/keyless**.

## What remains

- Run a complete local end-to-end check for news, history and saved timelines.
- Verify persistence after stopping and restarting the server.
- Validate the Render or Docker deployment files on a real host.
- Test real Groq/Gemini credentials if enhanced mode is wanted.
- Test real webhook delivery.
- Add authentication, access restriction and usage limits before public access.
- Add an independently labelled corpus for stronger accuracy evaluation.

## Current local URL

Open `http://127.0.0.1:8500/` on the same Windows PC as the running server.
