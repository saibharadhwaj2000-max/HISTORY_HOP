"""
HistoryHop - Advanced Evidence and Temporal Validation

Features:
1. Source evidence matching
2. Temporal consistency checking
3. Incomplete sentence detection
4. Conservative claim grounding
5. Semantic duplicate detection
6. Citation preservation
7. Heuristic candidate confidence scoring
8. Rule-based and Gemini extraction compatibility
"""

import re

from datetime import datetime
from html import unescape
from urllib.parse import urlsplit

from history_retrieval import (
    get_model,
    retrieve_ranked_history
)

from history_events import (
    remove_duplicate_events,
    extract_events,
    sort_events
)


SIMILARITY_THRESHOLD = 0.80

YEAR_PATTERN = r"\b(?:1[0-9]{3}|20[0-9]{2})\b"


def normalize_text(text):

    text = unescape(text or "")

    text = re.sub(r"<[^>]+>", " ", text)

    return re.sub(
        r"\s+", " ", text
    ).strip().lower()


def get_event_evidence(event):

    return (
        event.get("evidence")
        or event.get("description")
        or ""
    )


def validate_evidence(event, documents):
    """Match the original evidence against retrieved text."""

    evidence = normalize_text(
        get_event_evidence(event)
    )

    url = event.get("url", "")

    parsed = urlsplit(url)

    if parsed.scheme not in ("http", "https"):
        return False

    if not parsed.netloc or not evidence:
        return False

    for document in documents:

        if document.get("url") != url:
            continue

        source_text = normalize_text(
            document.get("description") or ""
        )

        if evidence in source_text:
            return True

    return False


def validate_temporal(event):
    """Check whether the event year is supported."""

    try:

        year = int(event["date"])

    except (ValueError, TypeError, KeyError):

        return False

    if not 1000 <= year <= datetime.now().year:
        return False

    evidence_years = set(
        re.findall(
            YEAR_PATTERN,
            get_event_evidence(event)
        )
    )

    description_years = set(
        re.findall(
            YEAR_PATTERN,
            event.get("description", "")
        )
    )

    if evidence_years != {str(year)}:
        return False

    if description_years - {str(year)}:
        return False

    return True


def validate_completeness(event):
    """Detect potentially incomplete event descriptions."""

    text = event.get("description", "").strip()

    if len(text.split()) < 8:
        return False

    incomplete_endings = (
        "U.S.",
        "U.K.",
        "e.g.",
        "i.e.",
        "Dr.",
        "Mr.",
        "Mrs.",
        "Prof.",
        "etc."
    )

    if text.endswith(incomplete_endings):
        return False

    if not text.endswith((".", "!", "?")):
        return False

    return True


def validate_grounding(event):
    """
    Conservative grounding check.

    Accept exact evidence-based descriptions.
    Flag rewritten descriptions for further review.
    """

    description = normalize_text(
        event.get("description", "")
    )

    evidence = normalize_text(
        get_event_evidence(event)
    )

    if not description or not evidence:
        return False

    return description in evidence


def calculate_confidence(event):
    """Calculate a heuristic candidate quality score."""

    evidence = float(
        event.get("evidence_valid", False)
    )

    temporal = float(
        event.get("temporal_valid", False)
    )

    completeness = float(
        event.get("completeness_valid", False)
    )

    grounding = float(
        event.get("grounding_valid", False)
    )

    relevance = float(
        event.get("relevance_score", 0.0)
    )

    relevance = max(0.0, min(1.0, relevance))

    score = (
        0.30 * evidence
        + 0.25 * temporal
        + 0.10 * completeness
        + 0.20 * grounding
        + 0.15 * relevance
    )

    return round(score, 4)


def validate_events(events, documents):

    validated = []
    rejected = []

    for event in events:

        result = event.copy()

        result["evidence"] = (
            get_event_evidence(event)
        )

        result["evidence_valid"] = (
            validate_evidence(event, documents)
        )

        result["temporal_valid"] = (
            validate_temporal(event)
        )

        result["completeness_valid"] = (
            validate_completeness(event)
        )

        result["grounding_valid"] = (
            validate_grounding(event)
        )

        reasons = []

        if not result["evidence_valid"]:

            reasons.append(
                "Missing source evidence"
            )

        if not result["temporal_valid"]:

            reasons.append(
                "Invalid or ambiguous date"
            )

        if not result["completeness_valid"]:

            reasons.append(
                "Potentially incomplete sentence"
            )

        if reasons:

            result["validation_status"] = "rejected"

            result["rejection_reasons"] = reasons

            result["confidence_score"] = (
                calculate_confidence(result)
            )

            rejected.append(result)

            continue

        if not result["grounding_valid"]:

            result["generated_description"] = (
                result["description"]
            )

            result["generated_title"] = (
                result.get("title", "")
            )

            result["description"] = (
                result["evidence"]
            )

            result["title"] = (
                f"Historical event - {result['date']}"
            )

            result["grounding_adjusted"] = True

            result["grounding_valid"] = (
                validate_grounding(result)
            )

            result["completeness_valid"] = (
                validate_completeness(result)
            )

            if not result["completeness_valid"]:

                result["validation_status"] = "rejected"

                result["rejection_reasons"] = [
                    "Potentially incomplete evidence"
                ]

                result["confidence_score"] = (
                    calculate_confidence(result)
                )

                rejected.append(result)

                continue

        else:

            result["grounding_adjusted"] = False

        result["confidence_score"] = (
            calculate_confidence(result)
        )

        result["validation_status"] = (
            "source-supported candidate"
        )

        validated.append(result)

    return validated, rejected


def collect_citations(event):
    """Preserve existing citations and original evidence."""

    citations = []

    for citation in event.get("citations", []):

        if citation not in citations:

            citations.append(citation.copy())

    current_citation = {
        "source": event.get("source", ""),
        "url": event.get("url", ""),
        "evidence": get_event_evidence(event)
    }

    if current_citation not in citations:

        citations.append(current_citation)

    return citations


def remove_semantic_duplicates(events):

    if not events:
        return []

    model = get_model()
    if model is None:
        return [dict(event, citations=collect_citations(event))
                for event in remove_duplicate_events(events)]

    events = sorted(
        events,
        key=lambda event: event.get(
            "confidence_score", 0.0
        ),
        reverse=True
    )

    descriptions = [
        event["description"]
        for event in events
    ]

    try:
        embeddings = model.encode(descriptions, normalize_embeddings=True)
    except (RuntimeError, OSError, ValueError, TypeError, ImportError):
        return [dict(event, citations=collect_citations(event))
                for event in remove_duplicate_events(events)]

    unique_events = []
    accepted_indices = []

    for index, event in enumerate(events):

        duplicate_index = None

        for previous in accepted_indices:

            if event["date"] != events[previous]["date"]:
                continue

            similarity = float(
                embeddings[index] @ embeddings[previous]
            )

            if similarity >= SIMILARITY_THRESHOLD:

                duplicate_index = previous

                break

        citations = collect_citations(event)

        if duplicate_index is None:

            result = event.copy()

            result["citations"] = citations

            unique_events.append(result)

            accepted_indices.append(index)

        else:

            position = accepted_indices.index(
                duplicate_index
            )

            existing_citations = (
                unique_events[position]["citations"]
            )

            for citation in citations:

                if citation not in existing_citations:

                    existing_citations.append(citation)

    return unique_events


def generate_validated_timeline(topic):

    from ai_provider import provider
    from history_pipeline import validated_candidates

    documents = retrieve_ranked_history(topic)

    validated, rejected = validated_candidates(topic, documents, {"provider": provider()})

    print(f"Passed screening: {len(validated)}")

    print(f"Rejected candidates: {len(rejected)}")

    adjusted = sum(
        event.get("grounding_adjusted", False)
        for event in validated
    )

    print(f"Descriptions grounded in evidence: {adjusted}")

    unique = remove_semantic_duplicates(validated)

    print(
        "Semantic duplicates removed:",
        len(validated) - len(unique)
    )

    print(f"Final timeline candidates: {len(unique)}")

    return sort_events(unique), rejected


if __name__ == "__main__":

    timeline, rejected = generate_validated_timeline(
        "Artificial intelligence"
    )

    print("\nHISTORYHOP - VALIDATED AI TIMELINE")

    print("=" * 60)

    for index, event in enumerate(timeline, 1):

        print(f"\nEvent {index}")

        print(f"Year: {event['date']}")

        print(f"Title: {event['title']}")

        print(f"Description: {event['description']}")

        print(f"Evidence: {get_event_evidence(event)}")

        print(f"Evidence valid: {event['evidence_valid']}")

        print(f"Temporal valid: {event['temporal_valid']}")

        print(f"Grounding valid: {event['grounding_valid']}")

        print(
            "Grounding adjusted:",
            event.get("grounding_adjusted", False)
        )

        print(f"Confidence: {event['confidence_score']}")

        print(f"Status: {event['validation_status']}")

        for citation in event["citations"]:

            print(f"Source: {citation['url']}")

        print("-" * 60)

    print("\nREJECTED EVENTS")

    print("=" * 60)

    for event in rejected:

        print(event["description"])

        print(event["rejection_reasons"])

        print("-" * 60)
