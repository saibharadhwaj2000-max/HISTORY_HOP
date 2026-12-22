
"""
HistoryHop - Historical Event Extraction
and Date Normalization
"""

import re
from datetime import datetime

from history_retrieval import retrieve_ranked_history


def normalize_date(year):
    """Normalize and validate a historical year."""

    try:
        year = int(year)

        if 1000 <= year <= datetime.now().year:
            return str(year)

    except (ValueError, TypeError):
        pass

    return None


def extract_events(documents):
    """Extract candidate events from source text."""

    events = []

    for document in documents:

        description = document.get("description") or ""

        sentences = re.split(
            r"(?<!\b[A-Z]\.)(?<=[.!?])\s+|\n+",
            description
        )

        for sentence in sentences:

            sentence = sentence.strip()

            if len(sentence) < 30:
                continue

            years = set(re.findall(
                r"\b(?:1[0-9]{3}|20[0-9]{2})\b",
                sentence
            ))

            # Avoid ambiguous sentences with multiple years.
            if len(years) != 1:
                continue

            year = normalize_date(next(iter(years)))

            if year is None:
                continue

            # A date attached to the original object does not date a replica.
            if re.search(rf"\b(?:replica|copy|reproduction) of (?:the |an? )?{year}\b",
                         sentence, re.I):
                continue

            # A work's vintage may describe an object, not when the action occurred.
            if re.search(rf"\b{year}\s+(?:novel|book|film|edition|model)\b", sentence, re.I):
                continue
            if re.search(rf"['’]s?\s+{year}\s+[A-Z]", sentence):
                continue

            events.append({
                "date": year,
                "date_precision": "year",
                "title": document.get("title", ""),
                "description": sentence,
                "source": document.get("source", ""),
                "url": document.get("url", ""),
                "relevance_score": document.get(
                    "relevance_score", 0
                ),
                "validation_status": "unverified"
            })

    return events


def remove_duplicate_events(events):
    """Remove repeated event descriptions."""

    unique_events = {}

    for event in events:

        description = re.sub(
            r"\W+", " ",
            event["description"].lower()
        ).strip()

        key = (event["date"], description)

        if key not in unique_events:
            unique_events[key] = event

        elif event["relevance_score"] > (
            unique_events[key]["relevance_score"]
        ):
            unique_events[key] = event

    return list(unique_events.values())


def sort_events(events):
    """Arrange events in chronological order."""

    return sorted(
        events,
        key=lambda event: (
            int(event["date"]),
            -event["relevance_score"]
        )
    )


def generate_timeline(topic):

    documents = retrieve_ranked_history(topic)

    events = extract_events(documents)

    print(f"\nExtracted candidates: {len(events)}")

    events = remove_duplicate_events(events)

    print(f"Unique candidates: {len(events)}")

    return sort_events(events)


if __name__ == "__main__":

    topic = "Artificial intelligence"

    timeline = generate_timeline(topic)

    print("\nHISTORYHOP - HISTORICAL TIMELINE")
    print("=" * 60)

    for index, event in enumerate(timeline, 1):

        print(f"\nEvent {index}")
        print(f"Year: {event['date']}")
        print(f"Title: {event['title']}")
        print(f"Description: {event['description']}")
        print(f"Source: {event['source']}")
        print(f"URL: {event['url']}")
        print(f"Relevance: {event['relevance_score']}")
        print(f"Status: {event['validation_status']}")
        print("-" * 60)

    if not timeline:
        print("No dated event candidates found.")

