"""Remote OK — public JSON feed of remote jobs, no auth.

API: https://remoteok.com/api  (first list entry is a legal notice, not a job)
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "remoteok"
API = "https://remoteok.com/api"


def _date(value: Any) -> str:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return ""


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    salary = ""
    low, high = raw.get("salary_min"), raw.get("salary_max")
    if low or high:
        salary = f"USD {'–'.join(str(x) for x in (low, high) if x)} / year".strip()
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or raw.get("slug") or ""),
        "url": str(raw.get("url") or raw.get("apply_url") or ""),
        "title": str(raw.get("position") or raw.get("title") or "").strip(),
        "company": str(raw.get("company") or "").strip(),
        "location": str(raw.get("location") or "Remote").strip(),
        "remote": True,
        "posted_at": _date(raw.get("epoch") or raw.get("date")),
        "salary": salary,
        "description": clean_description(raw.get("description") or ""),
    }


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    data = fetch(API)
    if not isinstance(data, list):
        raise SourceError("Remote-OK-Antwort ist keine Liste")
    limit = int((config or {}).get("max_jobs_per_board", 200))
    rows = [raw for raw in data if isinstance(raw, dict) and (raw.get("id") or raw.get("position"))]
    return [map_job(raw) for raw in rows[:limit]]
