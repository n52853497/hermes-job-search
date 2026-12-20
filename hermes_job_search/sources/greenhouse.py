"""Greenhouse job boards — public, no auth.

Board URL: https://boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true
``token`` is the board name in ``boards.greenhouse.io/<token>``.
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "greenhouse"
API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"


def map_job(token: str, raw: dict[str, Any]) -> dict[str, Any]:
    location = raw.get("location") or {}
    if isinstance(location, dict):
        location_name = str(location.get("name") or "")
    else:
        location_name = str(location or "")
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or ""),
        "url": str(raw.get("absolute_url") or ""),
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("company_name") or token).strip(),
        "location": location_name,
        "remote": None,
        "posted_at": str(raw.get("updated_at") or "")[:10],
        "salary": "",
        "description": clean_description(raw.get("content") or ""),
    }


def search(token: str, profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    data = fetch(API.format(token=token))
    if not isinstance(data, dict) or "jobs" not in data:
        raise SourceError(f"Greenhouse-Antwort für {token!r} hat kein jobs-Feld")
    limit = int((config or {}).get("max_jobs_per_board", 200))
    jobs = data.get("jobs") or []
    return [map_job(token, raw) for raw in jobs[:limit]]
