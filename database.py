"""Append-only HistoryHop storage. Connections belong to one short transaction."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS news_sources (
    name TEXT PRIMARY KEY, feed_url TEXT
);
CREATE TABLE IF NOT EXISTS collection_runs (
    id INTEGER PRIMARY KEY, collected_at TEXT NOT NULL, trigger TEXT NOT NULL,
    status TEXT NOT NULL, deduplication TEXT, errors TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY, first_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS article_versions (
    id INTEGER PRIMARY KEY, article_id TEXT NOT NULL REFERENCES articles(id),
    source TEXT NOT NULL REFERENCES news_sources(name), category TEXT NOT NULL,
    title TEXT NOT NULL, url TEXT NOT NULL, published_at TEXT, topic TEXT,
    details TEXT NOT NULL,
    UNIQUE(article_id, source, category, title, url, details)
);
CREATE TABLE IF NOT EXISTS collection_items (
    run_id INTEGER NOT NULL REFERENCES collection_runs(id),
    version_id INTEGER NOT NULL REFERENCES article_versions(id),
    position INTEGER NOT NULL, PRIMARY KEY(run_id, version_id), UNIQUE(run_id, position)
);
CREATE INDEX IF NOT EXISTS items_by_version ON collection_items(version_id, run_id);
CREATE TABLE IF NOT EXISTS timelines (
    id INTEGER PRIMARY KEY, topic TEXT NOT NULL, cache_key TEXT NOT NULL,
    generated_at TEXT NOT NULL, status TEXT NOT NULL, method TEXT, metadata TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS timeline_lookup ON timelines(cache_key, status, generated_at);
CREATE TABLE IF NOT EXISTS article_timelines (
    article_id TEXT NOT NULL REFERENCES articles(id),
    timeline_id INTEGER NOT NULL REFERENCES timelines(id),
    PRIMARY KEY(article_id, timeline_id)
);
CREATE TABLE IF NOT EXISTS historical_events (
    id INTEGER PRIMARY KEY, year INTEGER NOT NULL, description TEXT NOT NULL,
    data TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS timeline_events (
    timeline_id INTEGER NOT NULL REFERENCES timelines(id),
    event_id INTEGER NOT NULL REFERENCES historical_events(id),
    position INTEGER NOT NULL, PRIMARY KEY(timeline_id, event_id), UNIQUE(timeline_id, position)
);
CREATE TABLE IF NOT EXISTS notification_history (
    id INTEGER PRIMARY KEY, article_id TEXT NOT NULL REFERENCES articles(id),
    recorded_at TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notification_keys (
    story_key TEXT PRIMARY KEY, notification_id INTEGER REFERENCES notification_history(id)
);
CREATE TABLE IF NOT EXISTS archive_progress (
    source TEXT PRIMARY KEY, next_date TEXT NOT NULL,
    cursor INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
);
"""


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def now():
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "historyhop.sqlite3"
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("BEGIN;\n" + SCHEMA + "\nCOMMIT;")

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def record_collection(self, snapshot, trigger, feeds):
        stamp = snapshot.get("collected_at") or now()
        errors = snapshot["errors"]
        status = "failed" if len(errors) == len(feeds) else "partial" if errors else "success"
        with self.connection() as db:
            db.executemany("INSERT INTO news_sources VALUES (?,?) ON CONFLICT DO NOTHING",
                           [(name, feed[0]) for name, feed in feeds.items()])
            run = db.execute("""INSERT INTO collection_runs
                (collected_at,trigger,status,deduplication,errors) VALUES (?,?,?,?,?)""",
                (stamp, trigger, status, snapshot.get("deduplication"), encode(errors))).lastrowid
            for position, article in enumerate(snapshot["articles"]):
                db.execute("INSERT INTO articles VALUES (?,?) ON CONFLICT DO NOTHING",
                           (article["id"], stamp))
                db.execute("INSERT INTO news_sources(name) VALUES (?) ON CONFLICT DO NOTHING",
                           (article["source"],))
                # Exclude the changing timestamp so repeated polls reuse identical revisions.
                details = encode({k: v for k, v in article.items()
                                  if k not in {"id", "title", "url", "category", "source", "collected_at"}})
                identity = (article["id"], article["source"], article["category"],
                            article["title"], article["url"], details)
                db.execute("""INSERT INTO article_versions
                    (article_id,source,category,title,url,details,published_at,topic)
                    VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                    (*identity, article.get("published_at"), article.get("topic")))
                db.execute("""INSERT INTO collection_items(run_id,position,version_id)
                    SELECT ?,?,id FROM article_versions WHERE article_id=? AND source=?
                    AND category=? AND title=? AND url=? AND details=?""", (run, position, *identity))

    @staticmethod
    def _article(row):
        return dict(json.loads(row["details"]), id=row["article_id"], source=row["source"],
                    category=row["category"], title=row["title"], url=row["url"],
                    collected_at=row["collected_at"])

    def last_snapshot(self):
        with self.connection() as db:
            run = db.execute("""SELECT * FROM collection_runs WHERE id IN
                (SELECT run_id FROM collection_items) ORDER BY id DESC LIMIT 1""").fetchone()
            if not run:
                return None
            rows = db.execute("""SELECT v.*, r.collected_at FROM collection_items i
                JOIN article_versions v ON v.id=i.version_id JOIN collection_runs r ON r.id=i.run_id
                WHERE i.run_id=? ORDER BY i.position""", (run["id"],))
            return dict(articles=[self._article(row) for row in rows],
                        errors=json.loads(run["errors"]), collected_at=run["collected_at"],
                        deduplication=run["deduplication"])

    def archive(self, *, article_id=None, category=None, source=None, query=None,
                allowed_sources=None,
                published_from=None, published_to=None, limit=50, offset=0):
        # Rank compact IDs first. Don't sort repeated copies of full descriptions.
        match = "WHERE v.article_id=?" if article_id is not None else ""
        params = [article_id] if article_id is not None else []
        filters = ["seq=1"]
        filter_params = []
        for column, value, operator in (
            ("category", category, "="), ("source", source, "="),
            ("published_at", published_from, ">="),
            ("published_at", published_to, "<="),
        ):
            if value is not None:
                filters.append(f"{column}{operator}?")
                filter_params.append(value)
        if allowed_sources:
            filters.append(
                "source IN (" + ",".join("?" for _ in allowed_sources) + ")"
            )
            filter_params.extend(allowed_sources)
        if query:
            terms = query.casefold().split()
            for term in terms:
                filters.append("(title LIKE ? OR topic LIKE ? OR details LIKE ?)")
                filter_params.extend([f"%{term}%"] * 3)
        with self.connection() as db:
            rows = db.execute(f"""WITH recent AS (
                SELECT i.version_id, i.run_id, i.position,
                    ROW_NUMBER() OVER (PARTITION BY v.article_id ORDER BY i.run_id DESC) AS seq
                FROM article_versions v JOIN collection_items i ON v.id=i.version_id
                {match})
                SELECT v.*,r.collected_at FROM recent
                JOIN article_versions v ON v.id=recent.version_id
                JOIN collection_runs r ON r.id=recent.run_id
                WHERE {" AND ".join(filters)}
                ORDER BY published_at IS NULL, published_at DESC,
                    run_id DESC, position LIMIT ? OFFSET ?""",
                (*params, *filter_params, limit, offset))
            return [self._article(row) for row in rows]

    def archive_progress(self, source):
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM archive_progress WHERE source=?", (source,)
            ).fetchone()
            return dict(row) if row else None

    def update_archive_progress(self, source, next_date, cursor=0):
        stamp = now()
        with self.connection() as db:
            db.execute("""INSERT INTO archive_progress(source,next_date,cursor,updated_at)
                VALUES (?,?,?,?) ON CONFLICT(source) DO UPDATE SET
                next_date=excluded.next_date,cursor=excluded.cursor,
                updated_at=excluded.updated_at""",
                (source, next_date, cursor, stamp))

    @staticmethod
    def _link(db, article_id, timeline_id):
        if article_id:
            db.execute("INSERT INTO article_timelines VALUES (?,?) ON CONFLICT DO NOTHING",
                       (article_id, timeline_id))

    def cached_timeline(self, key, article_id):
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        with self.connection() as db:
            row = db.execute("""SELECT * FROM timelines WHERE cache_key=? AND status='complete'
                AND generated_at>=? ORDER BY generated_at DESC LIMIT 1""", (key, cutoff)).fetchone()
            if not row:
                return None
            self._link(db, article_id, row["id"])
            events = db.execute("""SELECT e.data FROM timeline_events t
                JOIN historical_events e ON e.id=t.event_id
                WHERE t.timeline_id=? ORDER BY t.position""", (row["id"],))
            return dict(json.loads(row["metadata"]), timeline=[json.loads(e[0]) for e in events],
                        cached=True, generated_at=row["generated_at"], timeline_id=row["id"])

    def record_timeline(self, key, topic, article_id, result):
        stamp = now()
        metadata = dict(result or {})
        events = metadata.pop("timeline", [])
        if result is None:
            status = "failed"
        elif not events:
            status = "empty"
        elif metadata.get("fallback_reason") or metadata.get("method") == "Curated summary":
            status = "fallback"
        else:
            status = "complete"
        with self.connection() as db:
            tid = db.execute("""INSERT INTO timelines
                (topic,cache_key,generated_at,status,method,metadata) VALUES (?,?,?,?,?,?)""",
                (topic, key, stamp, status, metadata.get("method"), encode(metadata))).lastrowid
            self._link(db, article_id, tid)
            for position, event in enumerate(events):
                data = encode(event)
                db.execute("""INSERT INTO historical_events(year,description,data) VALUES (?,?,?)
                    ON CONFLICT(data) DO NOTHING""", (int(event["date"]), event["description"], data))
                db.execute("""INSERT INTO timeline_events(timeline_id,position,event_id)
                    SELECT ?,?,id FROM historical_events WHERE data=?""", (tid, position, data))
        return {"cached": False, "generated_at": stamp, "timeline_id": tid}

    def notification_keys(self):
        with self.connection() as db:
            legacy = self.path.with_name("notifications.json")
            if legacy.exists() and not db.execute("SELECT 1 FROM notification_keys LIMIT 1").fetchone():
                keys = json.loads(legacy.read_text(encoding="utf-8"))
                if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                    raise ValueError("Invalid legacy notification history")
                db.executemany("INSERT INTO notification_keys VALUES (?,NULL) ON CONFLICT DO NOTHING",
                               [(k,) for k in keys])
            return {row[0] for row in db.execute("SELECT story_key FROM notification_keys")}

    def record_notifications(self, entries):
        stamp = now()
        with self.connection() as db:
            for article_id, keys, status in entries:
                db.execute("INSERT INTO articles VALUES (?,?) ON CONFLICT DO NOTHING", (article_id, stamp))
                nid = db.execute("""INSERT INTO notification_history(article_id,recorded_at,status)
                    VALUES (?,?,?)""", (article_id, stamp, status)).lastrowid
                if status != "failed":
                    db.executemany("INSERT INTO notification_keys VALUES (?,?) ON CONFLICT DO NOTHING",
                                   [(k, nid) for k in keys])
