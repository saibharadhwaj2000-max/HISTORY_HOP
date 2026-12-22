"""Scheduled and on-demand collection of public headlines."""
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import unescape
from threading import Lock

import httpx

from news_processor import LABELS, article_id, clean, deduplicate, features, utc_date

PIB = "Press Information Bureau, India"
PIB_ARCHIVE_URL = "https://archive.pib.gov.in/newsite/erelease.aspx"
NASA_ARCHIVE_URL = "https://www.nasa.gov/wp-json/wp/v2/posts"
FEEDS = {
    PIB: ("https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3&reg=3", "National"),
    "NASA": ("https://www.nasa.gov/feed/", "Science"),
}
ARCHIVE_FEEDS = {
    PIB: (PIB_ARCHIVE_URL, "National"),
    "NASA": (NASA_ARCHIVE_URL, "Science"),
}
DATE_RANGES = {"today", "7d", "1m", "3m", "6m"}
MAX_ARCHIVE_PAGES = 20


def _utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def shift_months(value, months):
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def date_range_bounds(period, now=None):
    """Return inclusive UTC bounds for a dashboard date period."""
    if period not in DATE_RANGES:
        raise ValueError("Unknown news date range")
    end = _utc(now or datetime.now(timezone.utc))
    if period == "today":
        start = end.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "7d":
        start = end - timedelta(days=7)
    else:
        start = shift_months(end, -{"1m": 1, "3m": 3, "6m": 6}[period])
    return start, end


def six_month_range(now=None):
    return date_range_bounds("6m", now)



def rows(source, content):
    if b"<!DOCTYPE" in content.upper():
        raise ValueError("Unexpected document type")
    channel = ET.fromstring(content).find("channel")
    if channel is None:
        raise ValueError("Missing RSS channel")
    for item in channel.findall("item"):
        yield (item.findtext("title"), item.findtext("link"),
               item.findtext("description"), item.findtext("pubDate"))


def make_article(source, title, url, description, published, collected_at):
    if not isinstance(title, str) or not isinstance(url, str):
        raise ValueError("Invalid article fields")
    title, url = clean(title), url.strip()
    if not title:
        raise ValueError("Missing article title")
    identity = article_id(url)
    description = clean(description)[:500]
    category, keywords, topic = features(title, description, FEEDS[source][1])
    return {
        "id": identity, "title": title, "source": source, "url": url,
        "description": description, "published_at": utc_date(published),
        "collected_at": collected_at, "category": category,
        "keywords": keywords, "topic": topic,
    }


def articles(source, content, collected_at):
    findings = {}
    for title, url, description, published in rows(source, content):
        try:
            article = make_article(source, title, url, description, published, collected_at)
        except (ValueError, KeyError):
            continue
        findings.setdefault(article["id"], article)
    return list(findings.values())


def download(client, url):
    for attempt in range(2):
        try:
            response = client.get(url)
            response.raise_for_status()
            return response.content
        except httpx.HTTPStatusError as exc:
            if (attempt or exc.response.status_code not in (500, 502, 503, 504)
                    or "Retry-After" in exc.response.headers):
                raise
        except httpx.TransportError:
            if attempt:
                raise
        time.sleep(0.5)


def collect_news():
    stamp = datetime.now(timezone.utc).isoformat()
    failures = {}
    items = []
    with httpx.Client(timeout=6, follow_redirects=True, max_redirects=3,
                      headers={"User-Agent": "HistoryHop/1.0 (academic news reader)"}) as client:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {name: pool.submit(download, client, url)
                    for name, (url, _) in FEEDS.items()}
            for name, job in jobs.items():
                try:
                    batch = articles(name, job.result(), stamp)
                    items.extend(batch)
                except httpx.HTTPStatusError as exc:
                    failures[name] = f"HTTP {exc.response.status_code}"
                except (httpx.HTTPError, ET.ParseError, ValueError, TypeError, KeyError) as exc:
                    failures[name] = type(exc).__name__
    latest, mode = deduplicate(items)
    return {"deduplication": mode, "collected_at": stamp, "articles": latest, "errors": failures}


def collect_nasa_archive(client, start, end, collected_at):
    """Retrieve NASA's official WordPress archive within a UTC date range."""
    items = []
    page = 1
    total_pages = 1
    while page <= total_pages:
        params = {
            "after": start.isoformat().replace("+00:00", "Z"),
            "before": end.isoformat().replace("+00:00", "Z"),
            "per_page": 100,
            "page": page,
            "_fields": "id,date_gmt,link,title,excerpt",
        }
        response = client.get(NASA_ARCHIVE_URL, params=params)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list):
            raise ValueError("Unexpected NASA archive response")
        total_pages = min(
            int(response.headers.get("X-WP-TotalPages", "1")),
            MAX_ARCHIVE_PAGES,
        )
        for post in data:
            if not isinstance(post, dict):
                continue
            title = post.get("title") or {}
            excerpt = post.get("excerpt") or {}
            published = post.get("date_gmt")
            try:
                items.append(make_article(
                    "NASA", title.get("rendered"), post.get("link"),
                    excerpt.get("rendered"), published + "Z" if published else None,
                    collected_at,
                ))
            except (ValueError, KeyError, TypeError):
                continue
        page += 1
    return items


def pib_callback_fields(client):
    response = client.get(PIB_ARCHIVE_URL)
    response.raise_for_status()
    fields = {}
    for tag in re.findall(r"<input\b[^>]*>", response.text, flags=re.I):
        name = re.search(r'name="([^"]*)"', tag, flags=re.I)
        value = re.search(r'value="([^"]*)"', tag, flags=re.I)
        if name and value:
            fields[name.group(1)] = unescape(value.group(1))
    if "__VIEWSTATE" not in fields:
        raise ValueError("Missing PIB archive form state")
    return fields


def collect_pib_archive(client, start, end, collected_at):
    """Read official PIB date callbacks without fetching release details."""
    fields = pib_callback_fields(client)
    items = []
    failed_dates = []
    day = start
    while day <= end:
        form = dict(fields)
        form["__CALLBACKID"] = "__Page"
        form["__CALLBACKPARAM"] = (
            f"1|{day.day}|{day.month}|{day.year}|0"
        )
        try:
            response = client.post(PIB_ARCHIVE_URL, data=form)
            response.raise_for_status()
            parts = response.text.split("~", 2)
            if len(parts) < 2 or not parts[0].startswith("0|1"):
                raise ValueError("Unexpected PIB callback response")
            for release_id, title in re.findall(
                r"<li\s+id\s*=\s*[\"'](\d+)[\"'][^>]*>(.*?)</li>",
                parts[1],
                flags=re.I | re.S,
            ):
                try:
                    items.append(make_article(
                        PIB, title,
                        f"https://archive.pib.gov.in/newsite/erelease.aspx?relid={release_id}",
                        "", day.date().isoformat() + "T00:00:00Z", collected_at,
                    ))
                except (ValueError, KeyError):
                    continue
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            failed_dates.append(day.date())
        day += timedelta(days=1)
    return items, failed_dates


def collect_archive(store, *, trigger="scheduled", now=None, pib_days=31):
    """Backfill the six-month official archive in bounded source chunks."""
    end = _utc(now or datetime.now(timezone.utc))
    cutoff, end = six_month_range(end)
    stamp = end.isoformat()
    items = []
    errors = {}
    attempted = False
    nasa_next_date = pib_next_date = None

    with httpx.Client(timeout=6, follow_redirects=True, max_redirects=3,
                      headers={"User-Agent": "HistoryHop/1.0 (academic news reader)"}) as client:
        nasa_progress = store.archive_progress("NASA")
        nasa_next = (datetime.fromisoformat(nasa_progress["next_date"]).date()
                     if nasa_progress else cutoff.date())
        if nasa_next <= end.date():
            attempted = True
            try:
                items.extend(collect_nasa_archive(client, cutoff, end, stamp))
            except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
                errors["NASA"] = type(error).__name__
            else:
                nasa_next_date = (end.date() + timedelta(days=1)).isoformat()

        pib_progress = store.archive_progress(PIB)
        pib_next = (datetime.fromisoformat(pib_progress["next_date"]).date()
                    if pib_progress else cutoff.date())
        if pib_next <= end.date():
            attempted = True
            process_end = min(pib_next + timedelta(days=max(1, min(pib_days, 31)) - 1),
                              end.date())
            try:
                pib_items, failed_dates = collect_pib_archive(
                    client,
                    datetime.combine(pib_next, datetime.min.time(), timezone.utc),
                    datetime.combine(process_end, datetime.min.time(), timezone.utc),
                    stamp,
                )
            except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
                errors[PIB] = type(error).__name__
            else:
                items.extend(pib_items)
                if failed_dates:
                    errors[PIB] = f"{len(failed_dates)} archive dates unavailable"
                    next_date = min(failed_dates)
                else:
                    next_date = process_end + timedelta(days=1)
                pib_next_date = next_date.isoformat()

    if not attempted:
        return None
    latest, mode = deduplicate(items)
    snapshot = {
        "deduplication": mode,
        "collected_at": stamp,
        "articles": latest,
        "errors": errors,
    }
    store.record_collection(snapshot, trigger, ARCHIVE_FEEDS)
    if nasa_next_date:
        store.update_archive_progress("NASA", nasa_next_date)
    if pib_next_date:
        store.update_archive_progress(PIB, pib_next_date)
    return snapshot


_lock = Lock()
_cached = None
_previous = None
_expires = 0
_last_attempt = 0
_manual_until = 0
_store_path = None
log = logging.getLogger("uvicorn.error")


def latest_news(*, trigger="read", store=None):
    """Coalesce overlapping reads, scheduled runs and explicit refreshes."""
    global _cached, _previous, _expires, _last_attempt, _manual_until, _store_path
    requested = time.monotonic()
    with _lock:
        path = store.path if store else None
        if path != _store_path:
            _cached = _previous = None
            _expires = _last_attempt = _manual_until = 0
            _store_path = path
        now = time.monotonic()
        if _cached is not None and (
            requested <= _last_attempt
            or (trigger == "read" and now < _expires)
            or (trigger == "manual" and now < _manual_until)
        ):
            return _cached
        try:
            fresh = collect_news()
        except Exception as error:
            log.warning("News %s failed (%s)", trigger, type(error).__name__)
            fresh = {"articles": [], "errors": {name: "Unavailable" for name in FEEDS},
                     "collected_at": datetime.now(timezone.utc).isoformat()}
        if store:
            store.record_collection(fresh, trigger, FEEDS)
            if trigger in {"scheduled", "manual"}:
                try:
                    collect_archive(store, trigger=trigger)
                except Exception as error:
                    log.warning("Archive backfill %s failed (%s)", trigger, type(error).__name__)
        _last_attempt = time.monotonic()
        if trigger == "manual":
            _manual_until = _last_attempt + 30
        errors = fresh.get("errors", {})
        failed = len(errors) == len(FEEDS)
        if failed and store and not (_cached and _cached["articles"]):
            _cached = store.last_snapshot()
        _expires = _last_attempt + (60 if errors else 300)
        if failed and _cached and _cached["articles"]:
            # Keep attribution and collection time of the last usable snapshot.
            _cached = {**_cached, "stale": True, "errors": errors}
        else:
            if _cached and _cached["articles"]:
                _previous = _cached
            _cached = fresh
        log.log(logging.WARNING if errors else logging.INFO,
                "News %s at %s: %d articles, failed feeds=%s", trigger,
                fresh.get("collected_at"), len(fresh["articles"]), list(errors))
        return _cached


def find_article(article_id, store=None):
    """Resolve a displayed headline even if the feed refreshed during selection."""
    if store:
        matches = store.archive(article_id=article_id, limit=1)
        return matches[0] if matches else None
    with _lock:
        snapshots = (_cached, _previous)
    if snapshots[0] is None:
        snapshots = (latest_news(),)
    for snapshot in snapshots:
        if snapshot:
            for article in snapshot["articles"]:
                if article["id"] == article_id:
                    return article
    if len(snapshots[0]["errors"]) == len(FEEDS):
        raise ConnectionError("News sources unavailable")
    return None


if __name__ == "__main__":
    print(json.dumps(collect_news(), indent=2))
