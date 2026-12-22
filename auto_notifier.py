"""One timed news collector per shared HistoryHop data directory."""
import html
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from delivery import send_webhook
from database import Database
from news_fetcher import FEEDS, latest_news
from news_processor import article_id


log = logging.getLogger("uvicorn.error")
DATA_DIR = Path(__file__).resolve().parent / ".historyhop"


def data_directory():
    configured = os.getenv("HISTORYHOP_DATA_DIR", "").strip()
    return Path(configured).expanduser() if configured else DATA_DIR


def enabled(name, default="false"):
    return os.getenv(name, default).strip().lower() in {"true", "1", "yes", "on"}


def interval_minutes():
    try:
        minutes = int(os.getenv("HISTORYHOP_REFRESH_MINUTES", "60"))
        if 0 < minutes <= threading.TIMEOUT_MAX // 60:
            return minutes
    except ValueError:
        pass
    log.warning("Invalid HISTORYHOP_REFRESH_MINUTES, using 60")
    return 60


def acquire_lock(directory):
    """The OS releases this lock on close or process exit, even after a crash."""
    directory.mkdir(parents=True, exist_ok=True)
    handle = (directory / "scheduler.lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise
    return handle


def notify_new(articles, directory, store=None):
    """Baseline the first batch and only acknowledge subsequent successful sends."""
    if not enabled("HISTORYHOP_NOTIFICATIONS"):
        return "disabled"
    if not os.getenv("AGENTSCOUT_WEBHOOK_URL", "").strip():
        return "no_webhook"
    if not articles:
        return "empty"

    store = store or Database(directory)
    seen = store.notification_keys()
    initial = not seen
    pending = []
    entries = []
    for article in articles:
        keys = {article["id"]}
        keys.update(article_id(ref["url"]) for ref in article.get("references", []))
        if keys <= seen:
            continue
        status = "baseline" if initial else "alias"
        if not initial and keys.isdisjoint(seen):
            pending.append(article)
            status = "sent"
        entries.append((article["id"], keys, status))
        seen.update(keys)
    if pending:
        lines = [f"{a['source']} — {a['title']} ({a['url']})" for a in pending]
        payload = {
            "subject": f"HistoryHop · {len(pending)} new headlines",
            "text": "\n".join(lines),
            "html": "<ul>" + "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ul>",
            "stories": pending, "next_actions": [],
        }
        try:
            sent = send_webhook(payload).get("sent")
        except (OSError, ValueError):
            sent = False
        if not sent:
            store.record_notifications([(a["id"], set(), "failed") for a in pending])
            return "failed"
    if entries:
        store.record_notifications(entries)
    return "baseline" if initial else "sent" if pending else "unchanged"


class NewsScheduler:
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory is not None else data_directory()
        self.store = Database(self.directory)
        self.minutes = interval_minutes()
        self.stop_event = threading.Event()
        self.thread = None
        self.state = "stopped"
        self.last_run = None
        self.next_run = None
        self.notification = "idle"

    def start(self):
        if self.thread and self.thread.is_alive():
            return False
        if not enabled("HISTORYHOP_AUTO_REFRESH", "true"):
            self.state = "disabled"
            return False
        try:
            handle = acquire_lock(self.directory)
        except OSError as error:
            self.state = "locked" if isinstance(error, (PermissionError, BlockingIOError)) else "unavailable"
            log.warning("News scheduler did not start. Check for another instance or directory access (%s)",
                        type(error).__name__)
            return False
        self.stop_event.clear()
        self.state = "running"
        self.thread = threading.Thread(target=self._run, args=(handle,),
                                       name="historyhop-news", daemon=True)
        try:
            self.thread.start()
        except Exception:
            handle.close()
            self.state = "stopped"
            raise
        return True

    def _run(self, handle):
        try:
            while not self.stop_event.is_set():
                self.next_run = None
                self.last_run = datetime.now(timezone.utc).isoformat()
                try:
                    snapshot = latest_news(trigger="scheduled", store=self.store)
                    failed = len(snapshot["errors"]) == len(FEEDS)
                    if failed:
                        self.notification = "sources_unavailable"
                    elif not self.stop_event.is_set():
                        self.notification = notify_new(snapshot["articles"], self.directory, self.store)
                        if self.notification in {"failed", "no_webhook"}:
                            log.warning("Scheduled news notification: %s", self.notification)
                except Exception as error:
                    failed = True
                    self.notification = "failed"
                    log.warning("Scheduled news cycle failed (%s)", type(error).__name__)
                delay = min(5, self.minutes) if failed else self.minutes
                self.next_run = (datetime.now(timezone.utc) + timedelta(minutes=delay)).isoformat()
                self.stop_event.wait(delay * 60)
        finally:
            handle.close()
            self.state = "stopped"
            self.next_run = None

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)

    def status(self):
        return {"state": self.state, "interval_minutes": self.minutes,
                "last_started_at": self.last_run, "next_run_at": self.next_run,
                "notification": self.notification}
