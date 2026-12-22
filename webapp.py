import os
import sqlite3
from threading import Lock
from contextlib import asynccontextmanager
from ai_provider import provider
from news_fetcher import (
    FEEDS, LABELS, latest_news, find_article, date_range_bounds,
)
from pathlib import Path
from agent_chat import ChatRequest, answer, configured
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name('.env'))

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from database import encode
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from auto_notifier import NewsScheduler


@asynccontextmanager
async def lifespan(app):
    scheduler = NewsScheduler()
    app.state.scheduler = scheduler
    app.state.store = scheduler.store
    scheduler.start()
    try:
        yield
    finally:
        scheduler.stop()
        app.state.store = None


app = FastAPI(title="HistoryHop", description="Historical timeline explorer", lifespan=lifespan)
app.state.store = None
# Serialize identical concurrent searches without holding a SQLite write lock over HTTP.
research_locks = [Lock() for _ in range(64)]
static_dir = Path(__file__).parent / "web"

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok", "provider": provider()}


@app.get("/api/chat")
def chat_status():
    return {"configured": configured(), "provider": provider()}


@app.post("/api/chat")
def chat(request: ChatRequest):
    if not request.question.strip():
        raise HTTPException(400, "Please enter a question.")
    return answer(request)


class HistoryRequest(BaseModel):
    topic: str
    refresh: bool = False


class SearchRequest(BaseModel):
    query: str
    scope: str = "recent"
    category: str | None = None
    source: str | None = None
    limit: int = 9
    offset: int = 0
    article_id: str | None = None


@app.exception_handler(sqlite3.Error)
async def storage_unavailable(request, error):
    return JSONResponse(status_code=503, content={"detail": "News storage is temporarily unavailable."})


@app.get("/api/news")
def news(category: str | None = None):
    return news_response(category)


@app.post("/api/news/refresh")
def refresh_news(category: str | None = None):
    return news_response(category, manual=True)


@app.get("/api/news/status")
def scheduler_status():
    return app.state.scheduler.status()


@app.get("/api/news/archive")
def news_archive(category: str | None = None, source: str | None = None,
                 date_range: str | None = None,
                 limit: int = Query(50, ge=1, le=100),
                 offset: int = Query(0, ge=0, le=2147483647)):
    if category is not None and category not in LABELS:
        raise HTTPException(400, "Unknown news category.")
    if source is not None and source not in FEEDS:
        raise HTTPException(400, "Unknown news source.")
    if app.state.store is None:
        raise HTTPException(503, "News storage is unavailable.")
    published_from = published_to = None
    if date_range is not None:
        try:
            published_from, published_to = date_range_bounds(date_range)
        except ValueError:
            raise HTTPException(400, "Unknown news date range.")
    rows = app.state.store.archive(
        category=category, source=source,
        published_from=published_from.isoformat() if published_from else None,
        published_to=published_to.isoformat() if published_to else None,
        limit=limit + 1, offset=offset,
    )
    return {
        "articles": rows[:limit],
        "has_more": len(rows) > limit,
        "offset": offset,
        "categories": list(LABELS),
        "sources": list(FEEDS),
        "collected_at": published_to.isoformat() if published_to else None,
    }


@app.post("/api/search")
def unified_search(req: SearchRequest):
    """Search stored news and, for Entire Search, invoke the historical engine."""
    query = req.query.strip()
    if not query:
        raise HTTPException(400, "Search query cannot be empty.")
    if len(query) > 300:
        raise HTTPException(400, "Search query must not exceed 300 characters.")
    if req.scope not in {"recent", "all"}:
        raise HTTPException(400, "Unknown search scope.")
    if req.category is not None and req.category not in LABELS:
        raise HTTPException(400, "Unknown news category.")
    if req.source is not None and req.source not in FEEDS:
        raise HTTPException(400, "Unknown news source.")
    if not 1 <= req.limit <= 100 or req.offset < 0:
        raise HTTPException(400, "Invalid pagination.")
    if app.state.store is None:
        raise HTTPException(503, "News storage is unavailable.")

    published_from = published_to = None
    if req.scope == "recent":
        latest_news(trigger="read", store=app.state.store)
        published_from, published_to = date_range_bounds("6m")

    rows = app.state.store.archive(
        query=query,
        category=req.category,
        source=req.source,
        allowed_sources=list(FEEDS),
        published_from=published_from.isoformat() if published_from else None,
        published_to=published_to.isoformat() if published_to else None,
        limit=req.limit + 1,
        offset=req.offset,
    )
    result = {
        "success": True,
        "query": query,
        "scope": req.scope,
        "category": req.category,
        "source": req.source,
        "news": rows[:req.limit],
        "has_more": len(rows) > req.limit,
        "offset": req.offset,
        "categories": list(LABELS),
        "sources": list(FEEDS),
        "timeline": [],
        "history_status": "not_requested",
    }
    if req.scope == "all":
        article = None
        if req.article_id:
            article = find_article(req.article_id, app.state.store)
            if article is None or article.get("source") not in FEEDS:
                raise HTTPException(404, "This headline is no longer available.")
        try:
            history = research(HistoryRequest(topic=query), req.article_id)
            result["timeline"] = history.get("timeline", [])
            result["history"] = history
            result["history_status"] = "complete"
        except HTTPException as error:
            result["history_status"] = "unavailable"
            result["history_error"] = (
                error.detail if isinstance(error.detail, str) else "Historical search unavailable."
            )
        if article:
            result["article"] = article
    return result


def news_response(category, manual=False):
    if category is not None and category not in LABELS:
        raise HTTPException(400, "Unknown news category.")
    data = latest_news(trigger="manual" if manual else "read", store=app.state.store)
    if len(data["errors"]) == len(FEEDS) and not data.get("stale"):
        raise HTTPException(503, detail=data["errors"])
    return {**data, "categories": list(LABELS), "sources": list(FEEDS),
            "articles": [a for a in data["articles"] if not category or a["category"] == category]}


@app.post("/api/news/{article_id}/history")
def article_history(article_id: str, req: HistoryRequest | None = None):
    """Research one server-sourced article, optionally with an edited topic."""
    try:
        article = find_article(article_id, app.state.store)
    except ConnectionError:
        raise HTTPException(503, "News sources are temporarily unavailable. Please retry later.")
    if article is None:
        raise HTTPException(404, "This headline is no longer available. Reload the headlines and select another.")
    request = req or HistoryRequest(topic=article["topic"])
    result = research(request, article_id)
    return {**result, "topic": request.topic.strip(), "article": article}


@app.post("/api/history")
def explore_history(req: HistoryRequest):
    return research(req)


def research(req, article_id=None):

    topic = req.topic.strip()

    if not topic:

        raise HTTPException(
            status_code=400,
            detail="Historical topic cannot be empty."
        )

    if len(topic) > 300:

        raise HTTPException(
            status_code=400,
            detail="Topic must not exceed 300 characters."
        )

    try:

        print(
            f"[HistoryHop] Exploring topic: {topic}"
        )

        from history_pipeline import run_history_pipeline

        store = app.state.store
        if store is None:
            return {"success": True, **run_history_pipeline(topic)}
        engine = provider()
        model = {"Groq": "GROQ_MODEL", "Gemini": "GEMINI_MODEL"}.get(engine)
        key = encode(["v1", " ".join(topic.casefold().split()), engine, os.getenv(model) if model else None])
        with research_locks[hash(key) % len(research_locks)]:
            if not req.refresh:
                saved = store.cached_timeline(key, article_id)
                if saved:
                    return {"success": True, **saved, "topic": topic}
            try:
                result = run_history_pipeline(topic)
            except Exception:
                store.record_timeline(key, topic, article_id, None)
                raise
            info = store.record_timeline(key, topic, article_id, result)
            return {"success": True, **result, **info, "topic": topic}

    except sqlite3.Error:
        raise
    except ConnectionError:
        raise HTTPException(503, "Search sources are temporarily unavailable. Please retry in a minute.")
    except Exception as e:

        print(
            "[HistoryHop] Historical exploration failed:",
            type(e).__name__
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Historical exploration failed. "
                "Check API configuration and connectivity."
            )
        )


@app.get("/")
@app.get("/index.html")
def root():
    return FileResponse(static_dir / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=static_dir, html=True), name="static")
app.mount("/web", StaticFiles(directory=static_dir, html=True), name="web_dir")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8500)))
