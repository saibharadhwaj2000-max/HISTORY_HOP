
"""
HistoryHop - Historical Retrieval and Hybrid Ranking

Features:
1. Historical query generation
2. Multi-source retrieval
3. URL-based deduplication
4. Keyword relevance
5. Semantic similarity
6. Temporal relevance
7. Hybrid ranking
"""

import re
from functools import lru_cache
from urllib.parse import urlsplit

from concurrent.futures import ThreadPoolExecutor

from news_sources import retrieve_historical_sources


ALPHA = 0.4
BETA = 0.4
GAMMA = 0.2

@lru_cache(maxsize=1)
def get_model():
    try:
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer(
            "all-MiniLM-L6-v2", local_files_only=True
        )
    except (ImportError, OSError, RuntimeError, ValueError):
        return None


def tokenize(text):
    stopwords = {
        "a", "an", "the", "of", "in", "on",
        "and", "to", "for", "is", "was",
        "with", "by", "from"
    }

    return {
        word
        for word in re.findall(
            r"\b[a-z0-9]+\b", text.lower()
        )
        if word not in stopwords
    }


def generate_historical_queries(topic):
    topic = topic.strip()

    return list(dict.fromkeys([
        topic,
        f"{topic} history",
        f"{topic} timeline",
        f"{topic} major milestones"
    ]))


def normalize_url(url):
    parsed = urlsplit(url)

    return (
        parsed.netloc.lower().removeprefix("www.")
        + parsed.path.rstrip("/")
        + ("?" + parsed.query if parsed.query else "")
    )


def remove_duplicates(documents):
    unique = {}

    for document in documents:
        url = document.get("url") or ""

        key = (
            normalize_url(url)
            if url
            else document.get("title", "").lower()
        )

        if key not in unique:
            unique[key] = document.copy()
            unique[key]["sources"] = [
                document.get("source")
            ]
        else:
            existing = unique[key]

            source = document.get("source")

            if source not in existing["sources"]:
                existing["sources"].append(source)

            if len(document.get("description") or "") > len(
                existing.get("description") or ""
            ):
                existing["description"] = (
                    document.get("description")
                )

    return list(unique.values())


def keyword_relevance(query, document):
    query_words = tokenize(query)

    document_words = tokenize(
        document.get("title", "") + " "
        + (document.get("description") or "")
    )

    if not query_words:
        return 0.0

    return len(
        query_words.intersection(document_words)
    ) / len(query_words)


def temporal_relevance(document):
    text = (
        document.get("title", "") + " "
        + (document.get("description") or "")
    ).lower()

    indicators = {
        "history", "historical", "timeline",
        "origin", "origins", "evolution",
        "milestone", "milestones",
        "founded", "invented", "introduced"
    }

    matches = tokenize(text).intersection(indicators)

    score = min(len(matches) / 3, 1.0)

    if re.search(r"\b(1[0-9]{3}|20[0-9]{2})\b", text):
        score = min(score + 0.2, 1.0)

    if "future history" in text:
        score *= 0.25

    return score


def hybrid_rank(query, documents):
    if not documents:
        return []

    model = get_model()
    if model is None:
        topic = query.removeprefix("Historical background and timeline of ")
        return rank_sources(topic, documents)

    texts = [
        document.get("title", "") + ". "
        + (document.get("description") or "")
        for document in documents
    ]

    try:
        query_embedding = model.encode(query, normalize_embeddings=True)
        document_embeddings = model.encode(texts, normalize_embeddings=True)
    except (RuntimeError, OSError, ValueError, TypeError, ImportError):
        return rank_sources(query.removeprefix("Historical background and timeline of "), documents)

    ranked_documents = []

    for document, embedding in zip(
        documents, document_embeddings
    ):
        keyword_score = keyword_relevance(
            query, document
        )

        semantic_score = max(
            0.0,
            min(1.0, float(query_embedding @ embedding))
        )

        temporal_score = temporal_relevance(document)

        final_score = (
            ALPHA * keyword_score
            + BETA * semantic_score
            + GAMMA * temporal_score
        )

        result = document.copy()

        result["keyword_score"] = round(
            keyword_score, 4
        )
        result["semantic_score"] = round(
            semantic_score, 4
        )
        result["temporal_score"] = round(
            temporal_score, 4
        )
        result["relevance_score"] = round(
            final_score, 4
        )

        ranked_documents.append(result)

    return sorted(
        ranked_documents,
        key=lambda item: item["relevance_score"],
        reverse=True
    )


def search_queries(queries):
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(retrieve_historical_sources, q) for q in queries]
        results = []
        failed = 0
        for job in jobs:
            try:
                results.extend(job.result())
            except (OSError, ValueError):
                failed += 1
        if jobs and failed == len(jobs):
            raise ConnectionError("Search temporarily unavailable")
        return results


def rank_sources(topic, documents):
    ranked = []
    for doc in documents:
        overlap = keyword_relevance(topic, doc)
        if overlap < 0.5 or not doc.get("description"):
            continue
        title = keyword_relevance(topic, {"title": doc["title"]})
        score = 0.45 * overlap + 0.4 * title + 0.15 * temporal_relevance(doc)
        ranked.append(dict(doc, relevance_score=round(score, 4)))
    return sorted(ranked, key=lambda doc: -doc["relevance_score"])


def retrieve_ranked_history(topic, limit=10):
    queries = generate_historical_queries(topic)

    documents = search_queries(queries)

    print(f"Retrieved documents: {len(documents)}")

    documents = remove_duplicates(documents)

    print(f"Unique documents: {len(documents)}")

    ranked = hybrid_rank(
        f"Historical background and timeline of {topic}",
        documents
    )

    return ranked[:limit]


if __name__ == "__main__":
    results = retrieve_ranked_history(
        "Artificial intelligence"
    )

    print("\nHISTORYHOP - RANKED RESULTS\n")

    for index, result in enumerate(results, 1):
        print(f"{index}. {result['title']}")
        print(f"Source: {result['source']}")
        print(f"Keyword: {result['keyword_score']}")
        print(f"Semantic: {result['semantic_score']}")
        print(f"Temporal: {result['temporal_score']}")
        print(f"Final Score: {result['relevance_score']}")
        print(f"URL: {result['url']}")
        print("-" * 60)
