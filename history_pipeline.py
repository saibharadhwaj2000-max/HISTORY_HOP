
"""
HistoryHop - Gap-Aware Historical
Retrieval and Refinement Pipeline

Features:
1. Multi-source historical retrieval
2. Hybrid relevance ranking
3. Local or provider-assisted extraction
4. Evidence and temporal validation
5. Historical gap detection
6. Iterative historical refinement
7. Semantic duplicate removal
8. Chronological timeline generation
"""

from ai_provider import provider, failure_reason
from summaries import summaries
from history_retrieval import (
    keyword_relevance, search_queries,
    retrieve_ranked_history,
    remove_duplicates,
    hybrid_rank
)



from history_events import sort_events, extract_events

from history_validation import (
    validate_events,
    remove_semantic_duplicates
)


GAP_THRESHOLD = 15
MAX_REFINEMENT_ROUNDS = 2
MAX_GAPS_PER_ROUND = 3
MAX_DOCUMENTS = 25


def detect_historical_gaps(events):

    years = sorted({
        int(event["date"])
        for event in events
    })

    gaps = []

    for start, end in zip(years, years[1:]):

        difference = end - start

        if difference >= GAP_THRESHOLD:

            gaps.append({
                "start": start,
                "end": end,
                "duration": difference
            })

    return sorted(
        gaps,
        key=lambda gap: gap["duration"],
        reverse=True
    )


def generate_gap_queries(topic, gaps):

    queries = []

    for gap in gaps[:MAX_GAPS_PER_ROUND]:

        start = gap["start"]
        end = gap["end"]

        queries.append(
            f"{topic} history milestones "
            f"between {start} and {end}"
        )

        queries.append(
            f"{topic} major developments "
            f"from {start} to {end}"
        )

    return list(dict.fromkeys(queries))


def validated_candidates(topic, documents, engine):
    """A failed provider stays disabled for the rest of this request."""
    if engine["provider"] and documents:
        try:
            from history_ai import extract_ai_events
            candidates = extract_ai_events(topic, documents)
            validated, rejected = validate_events(candidates, documents)
            if validated:
                return validated, rejected
            engine["fallback_reason"] = "no_supported_events"
        except Exception as error:
            engine["fallback_reason"] = failure_reason(error)
        engine["provider"] = None

    # A passing mention in a long article does not make all its dates relevant.
    candidates = [event for event in extract_events(documents)
                  if keyword_relevance(topic, event) >= 0.75]
    return validate_events(candidates, documents)


def process_documents(topic, documents, engine):
    validated, _ = validated_candidates(topic, documents, engine)
    return sort_events(remove_semantic_duplicates(validated))


def run_history_pipeline(topic):
    try:
        result = build_timeline(topic)
    except ConnectionError:
        saved = summaries(topic)
        if not saved:
            raise
        return {"method": "Curated summary", "timeline": saved,
                "remaining_gap_count": len(detect_historical_gaps(saved)),
                "fallback_reason": "sources_unavailable"}
    if not result["timeline"]:
        saved = summaries(topic)
        if saved:
            gaps = detect_historical_gaps(saved)
            result.update(method="Curated summary", timeline=saved,
                          final_event_count=len(saved), remaining_gaps=gaps,
                          remaining_gap_count=len(gaps))
    return result


def build_timeline(topic):

    topic = topic.strip()

    if not topic:
        raise ValueError("Topic cannot be empty")

    print("\n[HistoryHop] Initial retrieval")

    documents = retrieve_ranked_history(topic)

    engine = {"provider": provider(), "fallback_reason": None}
    timeline = process_documents(topic, documents, engine)
    initial_provider = engine["provider"]

    initial_count = len(timeline)

    print(f"Initial timeline events: {initial_count}")

    initial_gaps = detect_historical_gaps(
        timeline
    )

    print(f"Initial potential gaps: {len(initial_gaps)}")

    searched_queries = set()
    completed_rounds = 0

    for round_number in range(
        1, MAX_REFINEMENT_ROUNDS + 1
    ):

        gaps = detect_historical_gaps(timeline)

        if not gaps:

            print("\nNo large internal gaps detected.")

            break

        queries = generate_gap_queries(
            topic, gaps
        )

        queries = [
            query for query in queries
            if query not in searched_queries
        ]

        if not queries:

            print("\nNo new refinement queries.")

            break

        print(
            f"\nREFINEMENT ROUND {round_number}"
        )

        for gap in gaps:

            print(
                f"Potential gap: {gap['start']} "
                f"to {gap['end']} "
                f"({gap['duration']} years)"
            )

        searched_queries.update(queries)
        try:
            new_documents = search_queries(queries)
        except ConnectionError:
            break

        if not new_documents:

            print("No additional documents retrieved.")

            break

        combined = remove_duplicates(
            documents + new_documents
        )

        ranked = hybrid_rank(
            f"Historical background and "
            f"timeline of {topic}",
            combined
        )

        documents = ranked[:MAX_DOCUMENTS]

        new_timeline = process_documents(topic, documents, engine)
        new_timeline = [
            event for event in new_timeline
            if any(gap["start"] < int(event["date"]) < gap["end"]
                   for gap in gaps[:MAX_GAPS_PER_ROUND])
        ]

        previous_count = len(timeline)

        # Preserve previously accepted events.

        timeline = sort_events(
            remove_semantic_duplicates(
                timeline + new_timeline
            )
        )

        completed_rounds += 1

        print(f"Previous events: {previous_count}")

        print(f"Current events: {len(timeline)}")

        if len(timeline) <= previous_count:

            print("No additional unique events.")

            break

    final_gaps = detect_historical_gaps(timeline)

    return {
        "method": (initial_provider + " + Source text"
                   if initial_provider and not engine["provider"]
                   else engine["provider"] or "Source text"),
        "fallback_reason": engine["fallback_reason"],
        "topic": topic,
        "initial_event_count": initial_count,
        "final_event_count": len(timeline),
        "initial_gap_count": len(initial_gaps),
        "remaining_gap_count": len(final_gaps),
        "refinement_rounds": completed_rounds,
        "remaining_gaps": final_gaps,
        "timeline": timeline
    }


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()

    result = run_history_pipeline(
        "Artificial intelligence"
    )

    print("\nHISTORYHOP - REFINED TIMELINE")

    print("=" * 60)

    for index, event in enumerate(
        result["timeline"], 1
    ):

        print(f"\nEvent {index}")

        print(f"Year: {event['date']}")

        print(f"Description: {event['description']}")

        print(f"Confidence: {event.get('confidence_score', 'unscored')}")

        print(f"Status: {event.get('validation_status', result['method'])}")

        for citation in event["citations"]:

            print(f"Source: {citation['url']}")

        print("-" * 60)

    if result["method"] not in {"Gemini", "Groq"}:
        print(result["method"], len(result["timeline"]), "events")
        raise SystemExit(0)

    print("\nREFINEMENT SUMMARY")

    print("=" * 60)

    print(
        "Initial events:",
        result["initial_event_count"]
    )

    print(
        "Final events:",
        result["final_event_count"]
    )

    print(
        "Initial gaps:",
        result["initial_gap_count"]
    )

    print(
        "Remaining gaps:",
        result["remaining_gap_count"]
    )

    print(
        "Refinement rounds:",
        result["refinement_rounds"]
    )
