"""Offline diagnostic cases. Labels are synthetic, not published historical facts."""
import argparse
from collections import Counter
from unittest.mock import patch

import history_retrieval as retrieval
from history_events import extract_events
from history_validation import validate_events
from news_processor import features


HEADLINES = {
    "Sports": ["Cricket team wins championship", "Striker scores hat trick in final"],
    "Health": ["Vaccine trial opens at city hospital", "Doctors warn of flu outbreak"],
    "Business": ["Bank forecasts lower inflation", "Company shares jump after earnings"],
    "Politics": ["Parliament votes on election rules", "Voters choose next prime minister"],
    "National": ["India opens domestic rail corridor", "National census begins today"],
    "International": ["Bilateral treaty signed at summit", "Diplomats resume cross-border talks"],
    "Education": ["University announces scholarship", "Students prepare for exams"],
    "Environment": ["Climate measures cut emissions", "Wildfire threatens conservation area"],
    "Science": ["Astronomy team discovers satellite", "Telescope captures distant galaxy"],
    "Technology": ["Software update improves cybersecurity", "New chips accelerate AI"],
}
CASES = [
    ("In 1981 the research team completed its first successful field trial.", "1981"),
    ("The institute opened its first public laboratory in 1997.", "1997"),
    ("In 2003 the team launched a new satellite into orbit.", "2003"),
    ("In 2011 testing began.", "2011"),
    ("Between 1972 and 1974 the team expanded its laboratory.", None),
    ("The project was named after the hero of a 1925 novel.", None),
    ("The researchers plan to complete the project in 2099.", None),
    ("The city museum displays a replica of the 1902 engine.", None),
    ("The laboratory recently completed another important space experiment.", None),
]
QUERIES = [
    ("solar power", "Solar power", "Photovoltaic panels began supplying electricity in 1990."),
    ("moon landing", "Lunar exploration", "Astronauts landed on the lunar surface in 1969."),
    ("railway", "Train transport", "Passenger trains began running along the rail line in 1880."),
    ("vaccines", "Vaccines", "The vaccine programme introduced childhood immunisation in 1992."),
    ("computer networks", "Computer networks", "The first computers exchanged data packets in 1970."),
    ("wind energy", "Wind energy", "Wind turbines generated electricity for local towns in 1980."),
]


def evaluate(semantic=False):
    labels = [(label, features(title, "", "National")[0])
              for label, titles in HEADLINES.items() for title in titles]
    print("Headline examples with National default:", sum(a == b for a, b in labels), "/", len(labels))
    print("Misclassifications:", dict(Counter((a, b) for a, b in labels if a != b)))
    docs = [dict(title="Fixture", description=text, source="Fixture", url=f"https://example.org/{i}")
            for i, (text, _) in enumerate(CASES)]
    accepted, _ = validate_events(extract_events(docs), docs)
    expected = {(text, year) for text, year in CASES if year}
    found = {(e["description"], e["date"]) for e in accepted}
    tp = len(found & expected)
    print("Event precision:", tp, "/", len(found), "recall:", tp, "/", len(expected))
    print("Extra:", sorted(found - expected), "Missed:", sorted(expected - found))
    pool = [dict(title=title, description=text) for _, title, text in QUERIES]
    model = retrieval.get_model() if semantic else None
    if semantic and model is None:
        raise RuntimeError("Local MiniLM unavailable. No semantic score reported.")
    for mode in (["lexical", "hybrid"] if semantic else ["lexical"]):
        hits = 0
        with patch.object(retrieval, "get_model", return_value=model if mode == "hybrid" else None):
            for topic, target, _ in QUERIES:
                ranked = retrieval.hybrid_rank("Historical background and timeline of " + topic, pool)
                if mode == "hybrid" and (not ranked or "semantic_score" not in ranked[0]):
                    raise RuntimeError("Encoder fell back during evaluation")
                hits += int(bool(ranked) and ranked[0]["title"] == target)
        print(mode, "top-1:", hits, "/", len(QUERIES))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--semantic", action="store_true")
    evaluate(parser.parse_args().semantic)
