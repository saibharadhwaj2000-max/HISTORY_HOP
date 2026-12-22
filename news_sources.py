
"""
HistoryHop - Historical Data Source Integration

Retrieves candidate documents from Wikipedia.
"""

import json
from functools import lru_cache
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError

_wiki_lock = Lock()
_next_request = 0.0
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def fetch_json(url, params):
    """Retrieve JSON data from an external API."""

    try:
        request = Request(
            f"{url}?{urlencode(params)}",
            headers={
                "User-Agent": "HistoryHop/1.0 (Academic Research Prototype)",
                "Accept": "application/json"
            }
        )

        with urlopen(request, timeout=6) as response:
            return json.load(response)

    except Exception as error:
        print(f"[HistoryHop] Retrieval error: {error}")
        raise


def search_wikipedia(query, limit=1):
    global _next_request
    with _wiki_lock:
        if _next_request - monotonic() > 1:
            raise ConnectionError("Wikipedia is temporarily busy")
        sleep(max(0, _next_request - monotonic()))
        try:
            return _articles(query, limit, int(monotonic() // 3600))
        except HTTPError as error:
            if error.code == 429:
                _next_request = monotonic() + 30
            raise
        finally:
            _next_request = max(_next_request, monotonic() + 1)


@lru_cache(maxsize=64)
def _articles(query, limit, hour):
    """Retrieve relevant Wikipedia articles."""

    data = fetch_json(
        "https://en.wikipedia.org/w/api.php",
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": limit,
            "prop": "extracts|info",
            "exlimit": 1,
            "explaintext": 1,
            "inprop": "url",
            "format": "json"
        }
    )

    if "error" in data:
        raise ConnectionError("Search unavailable")
    results = []

    for page in data.get("query", {}).get("pages", {}).values():
        excerpt = page.get("extract") or ""
        if len(excerpt) > 30000:
            excerpt = excerpt[:30000]
            excerpt = excerpt[:excerpt.rfind(".") + 1]
        results.append({
            "title": page.get("title", ""),
            "description": excerpt,
            "url": page.get("fullurl", ""),
            "date": None,
            "source": "Wikipedia"
        })

    return results


def retrieve_historical_sources(query):
    """Retrieve candidate documents from Wikipedia."""
    try:
        return search_wikipedia(query)
    except (OSError, ValueError):
        raise ConnectionError("History source unavailable") from None


if __name__ == "__main__":
    query = "History of artificial intelligence"

    results = retrieve_historical_sources(query)

    print(f"\nRetrieved {len(results)} documents\n")

    for index, result in enumerate(results, 1):
        print(f"{index}. {result['title']}")
        print(f"Source: {result['source']}")
        print(f"Date: {result['date']}")
        print(f"URL: {result['url']}")
        print("-" * 60)
