"""Remotive — public remote jobs API, no auth.

API: https://remotive.com/api/remote-jobs?limit=200 (optional ``search=``)
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "remotive"
API = "https://remotive.com/api/remote-jobs"


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or ""),
        "url": str(raw.get("url") or ""),
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("company_name") or "").strip(),
        "location": str(raw.get("candidate_required_location") or "Remote").strip(),
        "remote": True,
        "posted_at": str(raw.get("publication_date") or "")[:10],
        "salary": str(raw.get("salary") or ""),
        "description": clean_description(raw.get("description") or ""),
    }


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    limit = int(cfg.get("max_jobs_per_board", 200))
    data = fetch(f"{API}?limit={limit}")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise SourceError("Remotive-Antwort hat kein jobs-Feld")
    return [map_job(raw) for raw in data["jobs"] if isinstance(raw, dict)][:limit]
