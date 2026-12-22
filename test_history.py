import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from webapp import app
from summaries import TOPICS


@patch.dict("os.environ", {"GOOGLE_API_KEY": "", "GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
class HistoryTests(unittest.TestCase):
    client = TestClient(app)

    def search(self, topic):
        return self.client.post("/api/history", json={"topic": topic})

    def test_input(self):
        for topic in [" ", "a" * 301]:
            self.assertEqual(self.search(topic).status_code, 400)

    def test_middle_initial(self):
        from history_events import extract_events
        sentence = "The project was proposed by John F. Kennedy in May 1961."
        event, = extract_events([{"description": sentence}])
        self.assertEqual(event["description"], sentence)

    def test_replica_year_is_not_an_event(self):
        from history_events import extract_events
        self.assertEqual(extract_events([{"description":
            "The exhibition features a reproduction of the 1930 illustrated guide."}]), [])

    @patch("history_pipeline.retrieve_ranked_history", side_effect=ConnectionError)
    def test_outage(self, search):
        for topic in TOPICS:
            data = self.search(topic).json()
            self.assertEqual(data["method"], "Curated summary")
            self.assertTrue(data["timeline"])
            for event in data["timeline"]:
                self.assertTrue(event["url"].startswith("https://"))
        self.assertEqual(self.search("Other topic").status_code, 503)

    @patch("history_validation.get_model", return_value=None)
    @patch("history_pipeline.retrieve_ranked_history")
    def test_source_timeline(self, search, model):
        search.return_value = [dict(title="Test topic", source="Fixture",
            url="https://example.org/article", description=(
                "In 1990 the project completed its second successful trial. "
                "In 1980 the team began working on the project. "
                "In 1980 the team began working on the project. "
                "The team compared results from 1981 and 1982."))]
        events = self.search("Test topic").json()["timeline"]
        self.assertEqual([event["date"] for event in events], ["1980", "1990"])
        self.assertTrue(all(event["confidence_score"] > 0 for event in events))

    @patch("history_pipeline.retrieve_ranked_history", return_value=[])
    def test_empty(self, search):
        self.assertEqual(self.search("No matches").json()["timeline"], [])

    @patch.dict("os.environ", {"GOOGLE_API_KEY": "test", "GEMINI_MODEL": "test-model"})
    @patch("history_validation.get_model", return_value=None)
    @patch("history_pipeline.retrieve_ranked_history")
    @patch("history_ai.get_gemini_client")
    def test_gemini_evidence(self, client, retrieve, model):
        import json
        quote = "In 1980 the team began working on the project."
        retrieve.return_value = [dict(title="Test topic", source="Fixture",
            description=quote, url="https://example.org/article", relevance_score=1)]
        event = dict(source_id=1, date="1980", evidence=quote,
                     description=quote, title="Project begins")
        generate = client.return_value.__enter__.return_value.models.generate_content
        generate.return_value.text = json.dumps({"events": [
            event, dict(event, date="1999"), dict(event, source_id=2),
            dict(event, evidence="In 1980 something else occurred.")]})
        data = self.search("Test topic").json()
        self.assertEqual(data["method"], "Gemini")
        self.assertEqual(generate.call_args.kwargs["model"], "test-model")
        self.assertEqual([e["date"] for e in data["timeline"]], ["1980"])
        self.assertTrue(data["timeline"][0]["citations"])

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test"})
    @patch("history_ai.get_gemini_client", side_effect=TimeoutError)
    @patch("history_pipeline.retrieve_ranked_history", return_value=[
        dict(title="Apollo 11", description="Insufficient evidence.", url="https://example.org")])
    @patch("agent_chat.generate", side_effect=TimeoutError)
    def test_provider_timeout(self, generate, search, build):
        self.assertEqual(self.search("Apollo 11").json()["method"], "Curated summary")
        result = self.client.post("/api/chat", json={"question": "2+3"}).json()
        self.assertEqual(result["mode"], "Reference mode")
        self.assertEqual(result["answer"], "2 + 3 = 5")

    @patch("history_ai.get_gemini_client")
    @patch("history_validation.get_model", return_value=None)
    @patch("history_retrieval.get_model", return_value=None)
    @patch("news_sources.search_wikipedia")
    def test_keyless_gap_retrieval(self, wiki, ranking, dedup, gemini):
        def sources(query):
            if "1980" not in query:
                return [dict(title="Test topic", source="Wikipedia",
                    url="https://example.org/wiki", description=(
                        "In 1980 the team began working on the project. "
                        "In 2000 the team completed the final project trial."))]
            return [dict(title="Test topic", source="Wikipedia",
                         url="https://example.org/wiki-gap",
                         description=("In 1990 the team completed a successful trial. "
                                      "In 2010 this team began investigating other research proposals."))]
        wiki.side_effect = sources
        data = self.search("Test topic").json()
        self.assertEqual(data["method"], "Source text")
        self.assertEqual([e["date"] for e in data["timeline"]], ["1980", "1990", "2000"])
        self.assertEqual(data["timeline"][1]["citations"][0]["source"], "Wikipedia")
        self.assertEqual(data["refinement_rounds"], 1)
        self.assertEqual(data["remaining_gap_count"], 0)
        gemini.assert_not_called()

    @patch("history_validation.get_model", return_value=None)
    @patch("history_pipeline.retrieve_ranked_history")
    @patch("history_pipeline.search_queries", side_effect=ConnectionError)
    def test_gap_outage_preserves_supported_events(self, queries, retrieve, model):
        retrieve.return_value = [dict(title="Test topic", url="https://example.org/test",
            source="Fixture", description=(
                "The project borrowed its name from a 1910 novel about exploration. "
                "In 1980 the team began working on the project. "
                "In 2000 the team completed the final project trial."))]
        data = self.search("Test topic").json()
        self.assertEqual([e["date"] for e in data["timeline"]], ["1980", "2000"])
        self.assertEqual(data["remaining_gap_count"], 1)

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test"})
    @patch("history_validation.get_model", return_value=None)
    @patch("history_pipeline.retrieve_ranked_history")
    @patch("history_ai.extract_ai_events")
    def test_local_recovery(self, extract, retrieve, model):
        retrieve.return_value = [dict(title="Test topic", source="Fixture",
            description="In 1980 the team began working on the project.",
            url="https://example.org/test")]
        for failure, reason in [(ImportError(), "missing_sdk"), (ConnectionError(), "network"),
                                (ValueError(), "invalid_response"), (None, "no_supported_events")]:
            extract.side_effect = failure
            extract.return_value = []
            data = self.search("Test topic").json()
            self.assertEqual(data["fallback_reason"], reason)
            self.assertEqual(data["timeline"][0]["date"], "1980")

    @patch.dict("os.environ", {"GOOGLE_API_KEY": " ", "GEMINI_API_KEY": "invalid"})
    @patch("history_validation.get_model", return_value=None)
    @patch("history_pipeline.retrieve_ranked_history")
    @patch("history_ai.get_gemini_client")
    def test_provider_failures(self, client, retrieve, model):
        import httpx
        retrieve.return_value = [dict(title="Test topic", source="Fixture",
            description="In 1980 the team began working on the project.",
            url="https://example.org/test", relevance_score=1)]
        for code, reason in [(401, "authentication"), (403, "authentication"),
                             (429, "rate_limit"), (503, "provider_error")]:
            with self.subTest(code=code):
                error = httpx.HTTPStatusError("private", request=httpx.Request("GET", "https://example.org"),
                                               response=httpx.Response(code))
                client.side_effect = error
                data = self.search("Test topic").json()
                self.assertEqual(data["method"], "Source text")
                self.assertEqual(data["fallback_reason"], reason)
                self.assertEqual(data["timeline"][0]["date"], "1980")
                self.assertNotIn("private", str(data))
                with patch("agent_chat.generate", side_effect=error):
                    response = self.client.post("/api/chat", json={"question": "2+3"}).json()
                    self.assertEqual(response["fallback_reason"], reason)
                    self.assertEqual(response["mode"], "Reference mode")

    @patch.dict("os.environ", {"GROQ_API_KEY": " ", "GOOGLE_API_KEY": "  "})
    def test_blank_keys(self):
        self.assertIsNone(self.client.get("/health").json()["provider"])
        self.assertFalse(self.client.get("/api/chat").json()["configured"])

    @patch("news_sources.search_wikipedia", side_effect=ConnectionError)
    def test_all_sources_down(self, wiki):
        self.assertEqual(self.search("Unknown topic").status_code, 503)
        self.assertEqual(self.search("Apollo 11").json()["method"], "Curated summary")

    @patch("news_sources.search_wikipedia", return_value=[{"title": "Test"}])
    def test_wikipedia_source(self, wiki):
        from news_sources import retrieve_historical_sources
        self.assertEqual(retrieve_historical_sources("Test"), wiki.return_value)

    @patch.dict("os.environ", {"GROQ_API_KEY": "test"})
    @patch("history_validation.get_model", return_value=None)
    @patch("history_pipeline.retrieve_ranked_history")
    @patch("ai_provider.httpx.post")
    def test_groq(self, post, retrieve, model):
        import json
        quote = "In 1980 the team began working on the project."
        retrieve.return_value = [dict(title="Test topic", source="Fixture",
            description=quote, url="https://example.org/article", relevance_score=1)]
        event = dict(source_id=1, date="1980", evidence=quote,
                     description=quote, title="Project begins")
        post.return_value.json.return_value = {"choices": [
            {"message": {"content": json.dumps({"events": [event]})}}]}
        data = self.search("Test topic").json()
        self.assertEqual(data["method"], "Groq")
        self.assertEqual(data["timeline"][0]["evidence"], quote)
        self.assertEqual(post.call_args.kwargs["json"]["response_format"]["type"], "json_object")
        post.return_value.json.return_value = {"choices": [{"message": {"content": "Hello"}}]}
        result = self.client.post("/api/chat", json={"question": "Hi",
            "history": [{"role": "model", "text": "Welcome"}]}).json()
        self.assertEqual(result, {"answer": "Hello", "mode": "Groq"})
        self.assertEqual(post.call_args.kwargs["json"]["messages"][1]["role"], "assistant")
