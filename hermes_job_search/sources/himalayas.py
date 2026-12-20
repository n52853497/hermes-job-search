"""Himalayas — public remote jobs API, no auth.

API: https://himalayas.app/jobs/api?limit=100&offset=0
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "himalayas"
API = "https://himalayas.app/jobs/api"


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    restrictions = raw.get("locationRestrictions")
    if isinstance(restrictions, list):
        location = ", ".join(str(x) for x in restrictions if x)
    else:
        location = str(restrictions or raw.get("location") or "Remote")
    posted = str(raw.get("pubDate") or raw.get("publishedAt") or "")
    return {
        "source": NAME,
        "source_id": str(raw.get("guid") or raw.get("id") or ""),
        "url": str(raw.get("applicationLink") or raw.get("url") or ""),
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("companyName") or raw.get("company") or "").strip(),
        "location": location or "Remote",
        "remote": True,
        "posted_at": posted[:10],
        "salary": "",
        "description": clean_description(raw.get("description") or raw.get("excerpt") or ""),
    }


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    limit = int(cfg.get("max_jobs_per_board", 200))
    count = min(int(cfg.get("count", 100)), 200)
    data = fetch(f"{API}?limit={count}&offset=0")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise SourceError("Himalayas-Antwort hat kein jobs-Feld")
    return [map_job(raw) for raw in data["jobs"] if isinstance(raw, dict)][:limit]
