import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import news_fetcher as news
import news_processor as processor
from webapp import app


class ProcessingTests(unittest.TestCase):
    def test_date_ranges(self):
        now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
        start, end = news.date_range_bounds("6m", now)
        self.assertEqual(start, datetime(2026, 6, 21, 12, tzinfo=timezone.utc))
        self.assertEqual(end, now)
        start, _ = news.date_range_bounds("1m", datetime(2026, 3, 31, tzinfo=timezone.utc))
        self.assertEqual(start, datetime(2026, 2, 28, tzinfo=timezone.utc))
        with self.assertRaises(ValueError):
            news.date_range_bounds("unsupported", now)

    def test_headline_topics(self):
        topic = processor.features("APOD: 2026 December 20 – Solar Eclipse", "", "Science")[2]
        self.assertEqual(topic, "Solar Eclipse")
        self.assertEqual(processor.features("NASA Takes Quantum Communications to Skies",
                                            "", "Science")[2], "Quantum Communications")

    def test_normalization(self):
        self.assertEqual(processor.clean(" &lt;b&gt;Mars&lt;/b&gt; <script>bad()</script> &amp; Earth "), "Mars & Earth")
        self.assertEqual(processor.article_id("https://www.Example.com/a/?b=1&utm_source=feed&a=2#part"),
                         processor.article_id("http://example.com/a?a=2&b=1"))
        self.assertNotEqual(processor.article_id("https://example.org/?id=1"),
                            processor.article_id("https://example.org/?id=2"))
        self.assertEqual(news.utc_date("2026-12-21T01:30:00+05:30"), "2026-12-20T20:00:00+00:00")
        self.assertIsNone(news.utc_date("invalid"))

    def test_features(self):
        category, keywords, topic = processor.features(
            "India launches national vaccine trial", "health and vaccine research", "Technology")
        self.assertEqual(category, "Health")
        self.assertEqual(keywords[0], "vaccine")
        self.assertEqual(topic, "national vaccine trial")

    def batch(self, *titles):
        return [dict(id=str(i), source=str(i), url=f"https://example.org/{i}",
                     title=t, published_at=None) for i, t in enumerate(titles)]

    @patch("news_processor.get_model", return_value=None)
    def test_lexical(self, model):
        rows, mode = processor.deduplicate(self.batch(
            "Mars mission launches in 2026", "Mars mission launches in 2026!",
            "Mars mission launches in 2027"))
        self.assertEqual(mode, "lexical")
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows[0]["references"]), 2)

    @patch("news_processor.get_model")
    def test_semantic(self, model):
        class Vector:
            def __matmul__(self, other):
                return 0.95
        model.return_value.encode.return_value = [Vector()] * 3
        batch = self.batch("NASA confirms Mars mission launch",
                           "NASA verifies Mars mission liftoff",
                           "NASA does not confirm Mars mission launch")
        rows, mode = processor.deduplicate(batch)
        self.assertEqual(mode, "semantic")
        self.assertEqual(len(rows), 2)
        model.return_value.encode.side_effect = RuntimeError()
        with self.assertLogs(level="WARNING"):
            rows, mode = processor.deduplicate(batch)
        self.assertEqual(mode, "lexical")
        self.assertEqual(len(rows), 3)


class NewsTests(unittest.TestCase):
    def test_nasa_archive(self):
        class Client:
            def get(self, url, params):
                self.params = params
                return httpx.Response(
                    200,
                    json=[{"date_gmt": "2026-12-20T12:00:00",
                           "link": "https://www.nasa.gov/story",
                           "title": {"rendered": "NASA Story"},
                           "excerpt": {"rendered": "Official update"}}],
                    headers={"X-WP-TotalPages": "1"},
                    request=httpx.Request("GET", url),
                )
        client = Client()
        rows = news.collect_nasa_archive(
            client,
            datetime(2026, 6, 21, tzinfo=timezone.utc),
            datetime(2026, 12, 21, tzinfo=timezone.utc),
            "now",
        )
        self.assertEqual(rows[0]["source"], "NASA")
        self.assertEqual(rows[0]["published_at"], "2026-12-20T12:00:00+00:00")
        self.assertEqual(client.params["page"], 1)

    def test_pib_archive_callback(self):
        class Client:
            def get(self, url):
                return httpx.Response(
                    200,
                    text='<input name="__VIEWSTATE" value="fixture" />',
                    request=httpx.Request("GET", url),
                )
            def post(self, url, data):
                self.data = data
                return httpx.Response(
                    200,
                    text="0|1~<ul><li id='296096' onclick='x'>Official PIB Story</li></ul>~",
                    request=httpx.Request("POST", url),
                )
        client = Client()
        day = datetime(2026, 12, 21, tzinfo=timezone.utc)
        rows, failed = news.collect_pib_archive(client, day, day, "now")
        self.assertEqual(failed, [])
        self.assertEqual(rows[0]["source"], news.PIB)
        self.assertEqual(rows[0]["published_at"], "2026-12-21T00:00:00+00:00")
        self.assertEqual(rows[0]["url"],
                         "https://archive.pib.gov.in/newsite/erelease.aspx?relid=296096")
        self.assertEqual(client.data["__CALLBACKPARAM"], "1|21|12|2026|0")

    def test_feed(self):
        item = "<item><title>Climate report</title><link>https://example.org/a</link></item>"
        rss = f"<rss><channel>{item}{item}<item><title>Broken</title></item></channel></rss>"
        row, = news.articles(news.PIB, rss.encode(), "now")
        self.assertIsNone(row["published_at"])
        self.assertEqual(row["category"], "Environment")
        self.assertEqual(row["source"], news.PIB)
        self.assertEqual(news.utc_date("Sun, 20 Dec 2026 05:30:00 +0530"),
                         "2026-12-20T00:00:00+00:00")

    def test_categories(self):
        self.assertEqual(len(news.LABELS), 10)
        for label, words in news.LABELS.items():
            data = (b"<rss><channel><item><title>" + words.split()[0].encode()
                    + b"</title><link>https://example.org/item</link></item></channel></rss>")
            row, = news.articles("NASA", data, "now")
            self.assertEqual(row["category"], label)

    @patch("news_fetcher.time.sleep")
    def test_retry(self, sleep):
        with httpx.Client() as client:
            with patch.object(client, "get", side_effect=httpx.ReadTimeout("timeout")) as get:
                with self.assertRaises(httpx.ReadTimeout):
                    news.download(client, "https://example.org")
                self.assertEqual(get.call_count, 2)
            response = httpx.Response(429, request=httpx.Request("GET", "https://example.org"))
            with patch.object(client, "get", return_value=response) as get:
                with self.assertRaises(httpx.HTTPStatusError):
                    news.download(client, "https://example.org")
                get.assert_called_once()

    @patch("news_fetcher.download")
    def test_partial(self, download):
        download.side_effect = lambda client, url: (
            b"<rss><channel><item><title>Software</title>"
            b"<link>https://example.org/software</link></item></channel></rss>"
            if "pib.gov" in url else b"bad")
        result = news.collect_news()
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(len(result["articles"]), 1)
        with patch("webapp.latest_news", return_value=result):
            client = TestClient(app)
            self.assertEqual(client.get("/api/news?category=Health").json()["articles"], [])
            self.assertEqual(client.get("/api/news?category=unknown").status_code, 400)
            result["errors"][news.PIB] = "timeout"
            self.assertEqual(client.get("/api/news").status_code, 503)

    @patch("news_fetcher._cached", None)
    @patch("news_fetcher._expires", 0)
    @patch("news_fetcher.collect_news")
    def test_cache(self, collect):
        collect.return_value = {"articles": [], "errors": {}}
        news.latest_news()
        news.latest_news()
        collect.assert_called_once()


@patch.dict("os.environ", {"GOOGLE_API_KEY": "", "GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
class ArticleHistoryTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        for name, value in [("_cached", None), ("_previous", None), ("_expires", 0)]:
            mock = patch.object(news, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        row, = news.articles("NASA", b"""<rss><channel><item>
            <title>NASA Takes Quantum Communications to Skies</title>
            <link>https://example.org/news</link>
            <pubDate>Sun, 20 Dec 2026 05:30:00 +0530</pubDate>
            </item></channel></rss>""", "2026-12-21T00:00:00+00:00")
        self.article = row
        self.url = f"/api/news/{row['id']}/history"
        feed = patch.object(news, "collect_news", return_value={"articles": [row], "errors": {}})
        self.collect = feed.start()
        self.addCleanup(feed.stop)

    @patch("history_validation.get_model", return_value=None)
    @patch("history_retrieval.get_model", return_value=None)
    @patch("news_sources.search_wikipedia")
    def test_article_pipeline(self, wiki, ranking, dedup):
        listed = self.client.get("/api/news").json()["articles"]
        self.assertEqual(listed, [self.article])
        wiki.assert_not_called()
        wiki.return_value = [dict(title="Quantum Communications", source="Wikipedia",
            url="https://example.org/wiki", description=(
                "In 2000 the team completed a demonstration of its communications system. "
                "In 1980 the team started planning the first demonstration. "
                "In 1980 the team started planning the first demonstration."))]
        def sources(query):
            if "1980" not in query:
                return [dict(title="Quantum Communications", source="Wikipedia",
                    url="https://example.org/wiki", description=(
                        "In 2000 the team completed a demonstration of its communications system. "
                        "In 1980 the team started planning the first demonstration. "
                        "In 1980 the team started planning the first demonstration."))]
            return [dict(title="Quantum Communications", source="Wikipedia",
                         url="https://example.org/wiki-gap", description=(
                             "In 1990 the team successfully tested its first experimental system."))]
        wiki.side_effect = sources
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["article"], self.article)
        self.assertEqual(result["topic"], "Quantum Communications")
        self.assertEqual([e["date"] for e in result["timeline"]], ["1980", "1990", "2000"])
        self.assertTrue(all(e["citations"] for e in result["timeline"]))
        self.assertEqual(result["refinement_rounds"], 1)
        self.collect.assert_called_once()

    @patch("history_pipeline.run_history_pipeline", return_value={"timeline": [], "method": "Source text"})
    def test_topic_override_and_invalid_input(self, run):
        for topic in (" ", "X" * 301):
            self.assertEqual(self.client.post(self.url, json={"topic": topic}).status_code, 400)
        run.assert_not_called()
        data = self.client.post(self.url, json={"topic": "  Optics ", "url": "https://invalid"}).json()
        run.assert_called_once_with("Optics")
        self.assertEqual(data["topic"], "Optics")
        self.assertEqual(data["article"]["url"], self.article["url"])
        self.assertEqual(data["timeline"], [])

    @patch("history_pipeline.run_history_pipeline", side_effect=ConnectionError)
    def test_feed_rotation_and_outage(self, run):
        self.client.get("/api/news")
        self.collect.return_value = {"articles": [dict(self.article, id="replacement")], "errors": {}}
        news._expires = 0
        self.client.get("/api/news")
        self.assertEqual(self.client.post(self.url).status_code, 503)
        run.assert_called_once_with(self.article["topic"])
        news._expires = 0
        self.client.get("/api/news")
        self.assertEqual(self.client.post(self.url).status_code, 404)
        run.assert_called_once()
