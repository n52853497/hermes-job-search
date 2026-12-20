"""The Muse — public jobs API, no key required for basic listings.

API: https://www.themuse.com/api/public/jobs?page=1
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "themuse"
API = "https://www.themuse.com/api/public/jobs"


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    company = raw.get("company") or {}
    locations = [str(loc.get("name") or "") for loc in (raw.get("locations") or []) if isinstance(loc, dict)]
    location = "; ".join(loc for loc in locations if loc)
    contents = raw.get("contents") or ""
    if isinstance(contents, list):
        contents = "\n".join(str(c) for c in contents)
    refs = raw.get("refs") or {}
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or ""),
        "url": str(refs.get("landing_page") or raw.get("short_name") or ""),
        "title": str(raw.get("name") or "").strip(),
        "company": str(company.get("name") if isinstance(company, dict) else company or "").strip(),
        "location": location,
        "remote": True if "remote" in location.lower() else None,
        "posted_at": str(raw.get("publication_date") or "")[:10],
        "salary": "",
        "description": clean_description(contents),
    }


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    pages = max(1, min(int(cfg.get("pages", 2)), 10))
    limit = int(cfg.get("max_jobs_per_board", 200))
    jobs: list[dict[str, Any]] = []
    for page in range(1, pages + 1):
        data = fetch(f"{API}?page={page}")
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise SourceError("TheMuse-Antwort hat kein results-Feld")
        rows = [raw for raw in data["results"] if isinstance(raw, dict)]
        jobs.extend(map_job(raw) for raw in rows)
        if len(rows) == 0 or len(jobs) >= limit:
            break
    return jobs[:limit]
