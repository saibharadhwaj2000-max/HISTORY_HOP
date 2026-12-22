"""Exercise the scheduler without waiting an hour or sending any webhooks."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import auto_notifier as notifier
import news_fetcher as news
from news_processor import article_id
from webapp import app


def story(name):
    url = f"https://example.org/{name}"
    return dict(title=name, url=url, id=article_id(url), source="Fixture", category="Science")


def snapshot(name):
    return {"articles": [story(name)], "errors": {}, "collected_at": name}


OUTAGE = {"articles": [], "errors": {key: "Timeout" for key in news.FEEDS}}


@patch.dict(os.environ, {"HISTORYHOP_AUTO_REFRESH": "true", "HISTORYHOP_REFRESH_MINUTES": "60",
                         "HISTORYHOP_NOTIFICATIONS": "false", "AGENTSCOUT_WEBHOOK_URL": ""})
class SchedulerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        for key, value in dict(_cached=None, _previous=None, _expires=0,
                               _last_attempt=0, _manual_until=0).items():
            reset = patch.object(news, key, value)
            reset.start()
            self.addCleanup(reset.stop)

    def test_interval(self):
        os.environ.pop("HISTORYHOP_REFRESH_MINUTES")
        self.assertEqual(notifier.interval_minutes(), 60)
        os.environ["HISTORYHOP_REFRESH_MINUTES"] = "15"
        self.assertEqual(notifier.interval_minutes(), 15)
        with self.assertLogs("uvicorn.error", "WARNING"):
            for value in ("0", "-1", "ten"):
                os.environ["HISTORYHOP_REFRESH_MINUTES"] = value
                self.assertEqual(notifier.interval_minutes(), 60)

    def test_data_directory_override(self):
        configured = self.path / "configured"
        os.environ["HISTORYHOP_DATA_DIR"] = str(configured)
        self.assertEqual(notifier.data_directory(), configured)
        scheduler = notifier.NewsScheduler()
        self.assertEqual(scheduler.directory, configured)
        self.assertTrue(configured.joinpath("historyhop.sqlite3").exists())

    @patch("auto_notifier.latest_news")
    def test_lifespan_and_single_owner(self, latest):
        ready = threading.Event()
        def load(**kwargs):
            ready.set()
            return snapshot("one")
        latest.side_effect = load
        scheduler = notifier.NewsScheduler(self.path)
        other = notifier.NewsScheduler(self.path)
        self.addCleanup(other.stop)
        with patch("webapp.NewsScheduler", return_value=scheduler), TestClient(app) as client:
            self.assertTrue(ready.wait(3))
            status = client.get("/api/news/status").json()
            self.assertEqual(status["interval_minutes"], 60)
            self.assertEqual(status["state"], "running")
            self.assertFalse(scheduler.start())
            with self.assertLogs("uvicorn.error", "WARNING"):
                self.assertFalse(other.start())
            latest.assert_called_once_with(trigger="scheduled", store=scheduler.store)
        self.assertFalse(scheduler.thread.is_alive())
        self.assertTrue(other.start())

    @patch("auto_notifier.latest_news")
    def test_disabled(self, latest):
        os.environ["HISTORYHOP_AUTO_REFRESH"] = "false"
        scheduler = notifier.NewsScheduler(self.path)
        self.assertFalse(scheduler.start())
        self.assertEqual(scheduler.status()["state"], "disabled")
        latest.assert_not_called()

    @patch("auto_notifier.latest_news", side_effect=[OUTAGE, RuntimeError(), snapshot("back")])
    def test_automatic_retry_then_normal_interval(self, latest):
        scheduler = notifier.NewsScheduler(self.path)
        delays = []
        def fast_forward(seconds):
            delays.append(seconds)
            if len(delays) == 3:
                scheduler.stop_event.set()
        with patch.object(scheduler.stop_event, "wait", side_effect=fast_forward), \
                self.assertLogs("uvicorn.error", "WARNING"):
            scheduler._run(notifier.acquire_lock(self.path))
        self.assertEqual(delays, [300, 300, 3600])
        self.assertEqual(latest.call_count, 3)

    @patch("news_fetcher.collect_archive")
    @patch("news_fetcher.collect_news", side_effect=[snapshot("old"), snapshot("fresh"), OUTAGE,
                                                     snapshot("recovered")])
    def test_refresh_and_recovery(self, collect, archive):
        os.environ["HISTORYHOP_AUTO_REFRESH"] = "false"
        scheduler = notifier.NewsScheduler(self.path)
        with patch("webapp.NewsScheduler", return_value=scheduler), \
                TestClient(app) as client, self.assertLogs("uvicorn.error", "INFO") as logs:
            self.assertEqual(client.get("/api/news").json()["collected_at"], "old")
            for _ in range(2):
                reply = client.post("/api/news/refresh?category=Science").json()
                self.assertEqual(reply["collected_at"], "fresh")
            self.assertEqual(collect.call_count, 2)
            stale = news.latest_news(trigger="scheduled", store=scheduler.store)
            self.assertTrue(stale["stale"])
            self.assertEqual(stale["articles"], [story("fresh")])
            self.assertEqual(news.latest_news(trigger="scheduled", store=scheduler.store),
                             snapshot("recovered"))
        self.assertTrue(any("WARNING" in message for message in logs.output))
        self.assertTrue(any("INFO" in message for message in logs.output))
        self.assertEqual(archive.call_count, 3)

    @patch("auto_notifier.send_webhook")
    def test_persistent_notification_history(self, send):
        old, new = story("old"), story("new")
        self.assertEqual(notifier.notify_new([old], self.path), "disabled")
        os.environ["HISTORYHOP_NOTIFICATIONS"] = "true"
        self.assertEqual(notifier.notify_new([old], self.path), "no_webhook")
        os.environ["AGENTSCOUT_WEBHOOK_URL"] = "https://example.invalid"
        self.assertEqual(notifier.notify_new([old], self.path), "baseline")
        send.assert_not_called()
        send.return_value = {"sent": False}
        self.assertEqual(notifier.notify_new([old, new], self.path), "failed")
        send.return_value = {"sent": True}
        self.assertEqual(notifier.notify_new([old, new, new], self.path), "sent")
        self.assertEqual(send.call_args.args[0]["stories"], [new])
        # Reload the on-disk ledger, including a duplicate from another source.
        alias = dict(story("alias"), references=[{"url": new["url"]}])
        self.assertEqual(notifier.notify_new([new, alias], self.path), "unchanged")
        self.assertEqual(notifier.notify_new([story("alias")], self.path), "unchanged")
        self.assertEqual(send.call_count, 2)
