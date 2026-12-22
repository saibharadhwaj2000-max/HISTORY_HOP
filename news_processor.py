"""Local news preprocessing and duplicate clustering within one collection."""
import hashlib
import html
import logging
import re
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit

from history_retrieval import get_model, normalize_url, tokenize

LABELS = {
    "Sports": "sports cricket football olympics tournament athlete championship soccer tennis hockey medal",
    "Education": "education school university exam students scholarship schools universities exams",
    "Health": "health hospital vaccine disease medical medicine healthcare cancer hospitals",
    "Environment": "climate environment emissions pollution biodiversity wildfire carbon warming conservation",
    "Politics": "election elections parliament voting ballot campaign senate parties",
    "Business": "business trade economy inflation markets investment bank gdp stocks finance banking earnings",
    "International": "international diplomacy bilateral summit treaty diplomatic embassy nations",
    "Technology": "technology software hardware ai computing cybersecurity programming database chips android linux",
    "Science": "science research space telescope astronomy satellite discovery physics biology",
    "National": "india national domestic",
}
STOP = set("the a an and on or for of is in at from to about this that as with by into are be how why what new now after before will has have its it was more than over under their our show ask hn says said up out via pdf video".split())
BREAK = STOP | set("launches unveils announces releases wins reports introduces opens shares reveals approves makes another every takes tests test gears extends greetings condoles visits".split())
DATE_PREFIX = re.compile(
    r"^.{0,16}:\s*\d{4}\s+[a-z]+\s+\d{1,2}\s*[-–—:]\s*", re.I
)


def clean(value):
    if not isinstance(value, str):
        return ""
    text = html.unescape(value)
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    return " ".join(re.sub(r"</?[a-zA-Z][^>]*>", " ", text).split())


def utc_date(value):
    if not isinstance(value, str):
        return None
    try:
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            date = parsedate_to_datetime(value)
        return date.astimezone(timezone.utc).isoformat() if date.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def article_id(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
        raise ValueError("Invalid article URL")
    query = sorted((k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                   if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid"})
    key = normalize_url(parsed._replace(query=urlencode(query)).geturl())
    return hashlib.sha256(key.encode()).hexdigest()


def features(title, description, default):
    headline, body = tokenize(title), tokenize(description)
    scores = {}
    for label, terms in LABELS.items():
        signals = set(terms.split())
        weight = 1 if label == "National" else 3
        scores[label] = weight * len(headline & signals) + min(2, len(body & signals))
    category = max(scores, key=scores.get) if any(scores.values()) else default
    # Keep the topic phrase in headline order, favouring terms repeated in the text.
    weights = Counter()
    phrases = []
    phrase = []
    subject = DATE_PREFIX.sub("", title)
    subject = re.sub(r"['’]s\b", " ", subject)
    for token in re.findall(r"[\w]+(?:[-'][\w]+)*|[^\w\s]", subject) + ["."]:
        word = token.casefold()
        if word in BREAK or not token[0].isalnum():
            if phrase:
                phrases.append(phrase)
                phrase = []
        else:
            phrase.append(token)
            weights[word] += 3 + int(word in body)
    for word in sorted(body - BREAK):
        if len(word) > 2:
            weights[word] += 1
    def score(group):
        # Prefer named subjects to a longer string of unrelated headline words.
        return sum(weights[t.casefold()] + int(t[0].isupper())
                   for t in group[:5] if not t.isdigit())
    topic = " ".join(max(phrases, key=score)[:5]) if phrases else title
    return category, [w for w, _ in weights.most_common(12)], topic[:300]


def deduplicate(items):
    """Compare newest first. Keep distinct numeric claims and all attribution."""
    ranked = sorted(items, key=lambda a: a["published_at"] or "", reverse=True)
    titles = [" ".join(re.findall(r"\w+[+#]*", a["title"].casefold())) for a in ranked]
    vectors = None
    if len(titles) > 1:
        try:
            model = get_model()
            if model is not None:
                vectors = model.encode(titles, normalize_embeddings=True, show_progress_bar=False)
        except Exception as error:
            logging.warning("News embeddings unavailable (%s)", type(error).__name__)
    kept = {}
    ids = {}
    for i, article in enumerate(ranked):
        match = ids.get(article["id"])
        if match is None:
            for j in kept:
                if titles[i] and titles[i] == titles[j]:
                    match = j
                    break
                if re.findall(r"\d+", titles[i]) != re.findall(r"\d+", titles[j]):
                    continue
                left, right = (set(titles[k].split()) - STOP for k in (i, j))
                if len(left & right) < 3 or (left ^ right) & {"not", "never", "no", "without"}:
                    continue
                overlap = len(left & right) / len(left | right)
                if overlap >= 0.9 or (vectors is not None and float(vectors[i] @ vectors[j]) >= 0.90):
                    match = j
                    break
        if match is None:
            match = i
            kept[i] = dict(article, references=[])
        ids[article["id"]] = match
        ref = {key: article[key] for key in ("source", "url")}
        if ref not in kept[match]["references"]:
            kept[match]["references"].append(ref)
    return list(kept.values()), "semantic" if vectors is not None else "lexical"
