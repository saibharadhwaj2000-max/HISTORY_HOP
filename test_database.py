"""Storage integration tests. Never use the workstation's HistoryHop database."""
import json
import os
import tempfile
import unittest
import httpx
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import auto_notifier
import news_fetcher
from database import Database
from webapp import app


def snapshot(stamp, title="Moon landing", identity="a", published_at=None, source="NASA"):
    return {"collected_at": stamp, "errors": {}, "deduplication": "lexical", "articles": [
        dict(id=identity, title=title, source=source, url="https://example.org/" + identity,
             published_at=published_at, collected_at=stamp, description="Mission update", topic="Apollo 11",
             category="Science", keywords=["apollo"], references=[])]}


RESULT = {"timeline": [{"date": "1969", "description": "The team landed on the Moon.",
                        "citations": [{"source": "Fixture", "url": "https://example.org/evidence"}]}],
          "method": "Source text", "remaining_gap_count": 0}


@patch.dict(os.environ, {"HISTORYHOP_AUTO_REFRESH": "false", "GROQ_API_KEY": "",
                         "GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""})
class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.db = Database(self.directory)
        mock = patch("webapp.NewsScheduler", side_effect=lambda: auto_notifier.NewsScheduler(self.directory))
        mock.start()
        self.addCleanup(mock.stop)

    def save(self, *args, **kwargs):
        self.db.record_collection(snapshot(*args, **kwargs), "manual", news_fetcher.FEEDS)

    def values(self, sql):
        with self.db.connection() as db:
            return [row[0] for row in db.execute(sql)]

    def test_revisions_and_rollback(self):
        self.save("t1")
        self.save("t2")
        self.save("t3", "Updated headline")
        self.assertEqual(self.values("SELECT first_seen FROM articles"), ["t1"])
        self.assertEqual(self.values("SELECT title FROM article_versions ORDER BY id"),
                         ["Moon landing", "Updated headline"])
        self.assertEqual(self.db.last_snapshot(), snapshot("t3", "Updated headline"))
        broken = snapshot("t4", identity="b")
        del broken["articles"][0]["url"]
        with self.assertRaises(KeyError):
            self.db.record_collection(broken, "scheduled", news_fetcher.FEEDS)
        self.assertEqual(self.values("SELECT count(*) FROM collection_runs"), [3])
        self.assertEqual(self.values("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.values("PRAGMA integrity_check"), ["ok"])

    def test_archive_date_and_source_filters(self):
        self.save("t1", identity="old", published_at="2026-06-20T00:00:00+00:00")
        self.save("t2", identity="start", published_at="2026-06-21T12:00:00+00:00")
        self.save("t3", identity="end", published_at="2026-12-21T00:00:00+00:00",
                  source=news_fetcher.PIB)
        rows = self.db.archive(
            published_from="2026-06-21T00:00:00+00:00",
            published_to="2026-12-21T00:00:00+00:00",
        )
        self.assertEqual([row["id"] for row in rows], ["end", "start"])
        self.assertEqual([row["id"] for row in self.db.archive(
            source=news_fetcher.PIB,
            published_from="2026-06-21T00:00:00+00:00",
        )], ["end"])

    def test_archive_progress(self):
        self.db.update_archive_progress("NASA", "2026-12-22")
        self.assertEqual(self.db.archive_progress("NASA")["next_date"], "2026-12-22")
        self.db.update_archive_progress("NASA", "2026-12-23")
        self.assertEqual(self.db.archive_progress("NASA")["next_date"], "2026-12-23")

    def test_archive_api_combined_filters_and_pagination(self):
        self.save("t1", identity="old", published_at="2026-06-20T00:00:00+00:00")
        self.save("t2", identity="start", published_at="2026-06-21T12:00:00+00:00")
        self.save("t3", identity="end", published_at="2026-12-21T00:00:00+00:00",
                  source=news_fetcher.PIB)
        self.save("t4", identity="recent", published_at="2026-12-20T00:00:00+00:00")
        with patch("webapp.date_range_bounds", return_value=(
            datetime(2026, 6, 21, 12, tzinfo=timezone.utc),
            datetime(2026, 12, 21, 12, tzinfo=timezone.utc),
        )):
            with TestClient(app) as client:
                page = client.get(
                    "/api/news/archive?date_range=6m&source=NASA"
                    "&category=Science&limit=1&offset=0"
                ).json()
                self.assertTrue(page["has_more"])
                self.assertEqual(page["articles"][0]["id"], "recent")
                second = client.get(
                    "/api/news/archive?date_range=6m&source=NASA"
                    "&category=Science&limit=1&offset=1"
                ).json()
                self.assertEqual(second["articles"][0]["id"], "start")

    @patch("history_pipeline.run_history_pipeline", return_value={
        "timeline": [{"date": "1956", "description": "Artificial intelligence began.",
                    "citations": [{"source": "Wikipedia",
                                   "url": "https://example.org/wiki"}]}],
        "method": "Source text", "remaining_gap_count": 0,
    })
    @patch("webapp.latest_news")
    def test_unified_search_scopes(self, latest, run):
        self.save("t1", title="Artificial intelligence update",
                  identity="ai", published_at="2026-12-20T00:00:00+00:00")
        self.save("t2", title="Ancient astronomy",
                  identity="old", published_at="2020-01-01T00:00:00+00:00")
        self.save("t3", title="Artificial intelligence legacy",
                  identity="legacy", published_at="2026-12-19T00:00:00+00:00",
                  source="Hacker News")
        latest.return_value = {"articles": [], "errors": {}}
        with patch("webapp.date_range_bounds", return_value=(
            datetime(2026, 6, 21, tzinfo=timezone.utc),
            datetime(2026, 12, 21, tzinfo=timezone.utc),
        )), TestClient(app) as client:
            recent = client.post("/api/search", json={
                "query": "Artificial intelligence", "scope": "recent",
            }).json()
            self.assertEqual([row["id"] for row in recent["news"]], ["ai"])
            self.assertEqual(recent["timeline"], [])
            run.assert_not_called()

            entire = client.post("/api/search", json={
                "query": "Artificial intelligence", "scope": "all",
            }).json()
            self.assertEqual([row["id"] for row in entire["news"]], ["ai"])
            self.assertEqual(entire["timeline"][0]["date"], "1956")
            self.assertEqual(entire["history_status"], "complete")
            run.assert_called_once_with("Artificial intelligence")
            legacy = client.post("/api/search", json={
                "query": "Artificial intelligence", "scope": "all",
                "article_id": "legacy",
            })
            self.assertEqual(legacy.status_code, 404)

    def test_unified_search_validation(self):
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/search", json={
                "query": " ", "scope": "recent",
            }).status_code, 400)
            self.assertEqual(client.post("/api/search", json={
                "query": "AI", "scope": "unknown",
            }).status_code, 400)

    @patch("news_processor.get_model", return_value=None)
    @patch("news_fetcher.collect_pib_archive")
    @patch("news_fetcher.collect_nasa_archive")
    def test_archive_backfill_and_progress(self, nasa, pib, model):
        nasa_article = snapshot(
            "archive", title="NASA archive update", identity="n",
            published_at="2026-12-20T00:00:00+00:00"
        )["articles"][0]
        pib_article = snapshot(
            "archive", title="PIB archive update", identity="p",
            published_at="2026-06-21T00:00:00+00:00",
            source=news_fetcher.PIB,
        )["articles"][0]
        nasa.return_value = [nasa_article]
        pib.return_value = ([pib_article], [])
        result = news_fetcher.collect_archive(
            self.db,
            trigger="manual",
            now=datetime(2026, 12, 21, 12, tzinfo=timezone.utc),
        )
        self.assertEqual(len(result["articles"]), 2)
        self.assertEqual(self.db.archive_progress("NASA")["next_date"], "2026-12-22")
        self.assertEqual(
            self.db.archive_progress(news_fetcher.PIB)["next_date"], "2026-07-22"
        )
        self.assertEqual(self.values("SELECT count(*) FROM collection_runs"), [1])

    @patch("history_validation.get_model", return_value=None)
    @patch("history_retrieval.get_model", return_value=None)
    @patch("news_processor.get_model", return_value=None)
    @patch("news_sources.search_wikipedia")
    @patch("news_fetcher.download")
    def test_collection_through_saved_timeline(self, download, wiki, *_):
        def feed(client, url):
            if "pib.gov" in url:
                raise httpx.ReadTimeout("temporary outage")
            return (b"<rss><channel><item><title>Solar Power</title>"
                    b"<link>https://example.org/story?utm_source=rss</link></item></channel></rss>")
        download.side_effect = feed
        def sources(query):
            if "1980" not in query:
                return [dict(title="Solar Power", source="Wikipedia",
                    url="https://example.org/wiki", description=(
                        "In 2000 the team completed a successful demonstration of its system. "
                        "In 1980 the team opened its first experimental laboratory."))]
            return [dict(title="Solar Power", source="Wikipedia",
                         url="https://example.org/wiki-gap",
                         description="In 1990 the engineers constructed the first experimental generator.")]
        wiki.side_effect = sources
        with TestClient(app) as client:
            data = client.get("/api/news").json()
            self.assertIn(news_fetcher.PIB, data["errors"])
            story, = data["articles"]
            self.assertEqual(len(story["references"]), 1)
            wiki.assert_not_called()
            path = f"/api/news/{story['id']}/history"
            first = client.post(path).json()
            self.assertEqual([e["date"] for e in first["timeline"]], ["1980", "1990", "2000"])
            self.assertEqual(first["remaining_gap_count"], 0)
            self.assertEqual(first["timeline"][1]["citations"][0]["url"], "https://example.org/wiki-gap")
        wiki.reset_mock()
        with TestClient(app) as client:
            saved = client.post(path).json()
            self.assertTrue(saved["cached"])
            self.assertEqual(saved["timeline"], first["timeline"])
            wiki.assert_not_called()
        self.assertEqual(self.values("SELECT status FROM collection_runs"), ["partial"])

    @patch("news_fetcher.collect_news", side_effect=ConnectionError)
    def test_restore_on_outage(self, collect):
        self.save("before")
        with TestClient(app) as client:
            data = client.get("/api/news").json()
            self.assertTrue(data["stale"])
            self.assertEqual(data["articles"], snapshot("before")["articles"])
            self.assertEqual(self.values("SELECT status FROM collection_runs ORDER BY id"),
                             ["success", "failed"])

    @patch("history_pipeline.run_history_pipeline", return_value=RESULT)
    def test_restart_archive_reuse_and_refresh(self, run):
        self.save("t1")
        self.save("t2", "Second article", "b")
        with TestClient(app) as client:
            page = client.get("/api/news/archive?limit=1&category=Science").json()
            self.assertTrue(page["has_more"])
            self.assertEqual(page["articles"][0]["id"], "b")
            self.assertEqual(client.get("/api/news/archive?offset=1").json()["articles"][0]["id"], "a")
            self.assertEqual(client.get("/api/news/archive?category=Health").json()["articles"], [])
            first = client.post("/api/news/a/history").json()
            self.assertFalse(first["cached"])
        with TestClient(app) as client:
            second = client.post("/api/news/b/history").json()
            self.assertEqual(first["timeline_id"], second["timeline_id"])
            self.assertEqual(second["article"]["id"], "b")
            self.assertEqual(second["timeline"], RESULT["timeline"])
            self.assertTrue(second["cached"])
            topic = {"topic": "apollo  11"}
            self.assertTrue(client.post("/api/history", json=topic).json()["cached"])
            run.assert_called_once()
            updated = client.post("/api/history", json=dict(topic, refresh=True)).json()
            self.assertNotEqual(updated["timeline_id"], first["timeline_id"])
        self.assertEqual(self.values("SELECT count(*) FROM article_timelines"), [2])
        self.assertEqual(self.values("SELECT count(*) FROM historical_events"), [1])

    @patch("history_pipeline.run_history_pipeline", side_effect=[
        ConnectionError(), {"timeline": []}, dict(RESULT, fallback_reason="timeout"), RESULT, RESULT])
    def test_retry_and_provider_separation(self, run):
        with TestClient(app) as client:
            def search():
                return client.post("/api/history", json={"topic": "Apollo 11"})
            self.assertEqual(search().status_code, 503)
            for _ in range(3):
                self.assertFalse(search().json()["cached"])
            self.assertTrue(search().json()["cached"])
            with patch.dict(os.environ, {"GEMINI_API_KEY": "fixture-only"}):
                self.assertFalse(search().json()["cached"])
        self.assertEqual(self.values("SELECT status FROM timelines ORDER BY id"),
                         ["failed", "empty", "fallback", "complete", "complete"])

    @patch("history_pipeline.run_history_pipeline", return_value=RESULT)
    def test_expired_timeline_retained(self, run):
        with TestClient(app) as client:
            request = {"topic": "Apollo 11"}
            with patch("database.now", return_value="2000-01-01T00:00:00+00:00"):
                old = client.post("/api/history", json=request).json()
            fresh = client.post("/api/history", json=request).json()
            self.assertFalse(fresh["cached"])
            self.assertNotEqual(old["timeline_id"], fresh["timeline_id"])
            self.assertEqual(self.values("SELECT count(*) FROM timelines"), [2])
            self.assertEqual(run.call_count, 2)

    @patch("history_pipeline.run_history_pipeline", return_value=RESULT)
    def test_parallel_requests(self, run):
        self.save("start")
        with TestClient(app) as client, ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda _: client.post("/api/news/a/history").json(), range(6)))
        self.assertEqual(sum(not r["cached"] for r in replies), 1)
        self.assertEqual(self.values("SELECT count(*) FROM article_timelines"), [1])
        run.assert_called_once()

    def test_legacy_notifications(self):
        old = self.directory / "notifications.json"
        old.write_text(json.dumps(["existing"]), encoding="utf-8")
        self.assertEqual(self.db.notification_keys(), {"existing"})
        self.db.record_notifications([("a", {"a"}, "failed")])
        self.assertNotIn("a", self.db.notification_keys())
        self.db.record_notifications([("a", {"a", "alias"}, "sent")])
        self.assertEqual(Database(self.directory).notification_keys(), {"existing", "a", "alias"})
        self.assertEqual(old.read_text(encoding="utf-8"), json.dumps(["existing"]))
        self.assertEqual(self.values("SELECT status FROM notification_history ORDER BY id"), ["failed", "sent"])
