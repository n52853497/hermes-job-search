"""We Work Remotely — public RSS feeds, no auth.

Feeds: https://weworkremotely.com/categories/remote-programming-jobs.rss
       https://weworkremotely.com/remote-jobs.rss (all categories)
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

from .base import SourceError, clean_description, http_text

NAME = "weworkremotely"
DEFAULT_FEEDS = (
    "https://weworkremotely.com/remote-jobs.rss",
    "https://weworkremotely.com/categories/remote-programming-jobs.rss",
)
_TAG_RE = re.compile(r"<[^>]+>")


def _text(node: ET.Element, *names: str) -> str:
    for child in node:
        local = child.tag.rsplit("}", 1)[-1].lower()
        if local in names or any(local.endswith(name) for name in names):
            return (child.text or "").strip()
    return ""


def _date(value: str) -> str:
    if not value:
        return ""
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return value[:10]


def parse_feed(xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SourceError(f"WWR-Feed ist kein gültiges XML: {exc}") from exc
    jobs: list[dict[str, Any]] = []
    for item in root.iter("item"):
        title_raw = _text(item, "title")
        company, _, role = title_raw.partition(":")
        if not role:
            company, role = "", title_raw
        link = _text(item, "link")
        guid = _text(item, "guid") or link
        jobs.append({
            "source": NAME,
            "source_id": hashlib.sha1(guid.encode()).hexdigest()[:16] if guid else "",
            "url": link,
            "title": role.strip(),
            "company": company.strip(),
            "location": _text(item, "region", "country") or "Remote",
            "remote": True,
            "posted_at": _date(_text(item, "pubdate")),
            "salary": "",
            "description": clean_description(_text(item, "description")),
        })
    return jobs


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_text) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    feeds = cfg.get("feeds") or list(DEFAULT_FEEDS)
    limit = int(cfg.get("max_jobs_per_board", 200))
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    errors: list[str] = []
    for feed in feeds:
        try:
            rows = parse_feed(fetch(feed))
        except SourceError as exc:
            errors.append(str(exc))
            continue
        for job in rows:
            key = job["url"] or job["source_id"]
            if key in seen:
                continue
            seen.add(key)
            jobs.append(job)
    if not jobs and errors:
        raise SourceError("; ".join(errors))
    return jobs[:limit]
