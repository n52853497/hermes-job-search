"""Arbeitnow job board — public JSON API, no auth.

API: https://www.arbeitnow.com/api/job-board-api?page=1
German board with English/German postings; ``max_pages`` limits the paging.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "arbeitnow"
API = "https://www.arbeitnow.com/api/job-board-api"


def _date(value: Any) -> str:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return ""


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": NAME,
        "source_id": str(raw.get("slug") or raw.get("url") or ""),
        "url": str(raw.get("url") or ""),
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("company_name") or "").strip(),
        "location": str(raw.get("location") or "").strip(),
        "remote": bool(raw.get("remote")) if raw.get("remote") is not None else None,
        "posted_at": _date(raw.get("created_at")),
        "salary": "",
        "description": clean_description(raw.get("description") or ""),
    }


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    max_pages = max(1, min(int(cfg.get("max_pages", 2)), 10))
    limit = int(cfg.get("max_jobs_per_board", 200))
    jobs: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        url = API if page == 1 else f"{API}?page={page}"
        data = fetch(url)
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise SourceError("Arbeitnow-Antwort hat kein data-Feld")
        rows = [raw for raw in data["data"] if isinstance(raw, dict)]
        jobs.extend(map_job(raw) for raw in rows)
        if len(rows) == 0 or len(jobs) >= limit:
            break
    return jobs[:limit]
