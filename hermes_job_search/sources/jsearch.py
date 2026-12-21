"""JSearch (Google for Jobs) — optional, needs an API key.
Covers LinkedIn, Indeed, Glassdoor, StepStone and more through Google for Jobs.
Hosts: ``openwebninja`` (https://api.openwebninja.com/jsearch/search-v2, header
x-api-key) or ``rapidapi`` (https://jsearch.p.rapidapi.com/search-v2, headers
X-RapidAPI-Key/X-RapidAPI-Host). The older ``/search`` path returns 404 on
RapidAPI since v5; ``/search-v2`` answers with ``data.jobs`` (plus ``cursor``).
Keys live only in local ``config.json``.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from .base import SourceError, clean_description, http_json

NAME = "jsearch"
HOSTS = {
    "openwebninja": "https://api.openwebninja.com/jsearch/search-v2",
    "rapidapi": "https://jsearch.p.rapidapi.com/search-v2",
}


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    city = str(raw.get("job_city") or "").strip()
    country = str(raw.get("job_country") or "").strip()
    location = ", ".join(p for p in (city, country) if p)
    if not location:
        location = str(raw.get("job_location") or "").strip()
    return {
        "source": NAME,
        "source_id": str(raw.get("job_id") or ""),
        "url": str(raw.get("job_apply_link") or raw.get("job_google_link") or ""),
        "title": str(raw.get("job_title") or "").strip(),
        "company": str(raw.get("employer_name") or "").strip(),
        "location": location,
        "remote": bool(raw.get("job_is_remote")),
        "posted_at": str(raw.get("job_posted_at_datetime_utc") or "")[:10],
        "description": clean_description(
            raw.get("job_description") or raw.get("job_highlights") or ""),
    }


def _headers(host: str, key: str) -> dict[str, str]:
    if host == "rapidapi":
        return {"X-RapidAPI-Key": key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
    return {"x-api-key": key}


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    key = str(cfg.get("api_key") or "").strip()
    if not key:
        raise SourceError("JSearch ist eingeschaltet, aber api_key fehlt in config.json")
    host = str(cfg.get("host") or "openwebninja").lower()
    if host not in HOSTS:
        raise SourceError(f"JSearch: unbekannter host {host!r} (openwebninja oder rapidapi)")
    query = str(cfg.get("query") or "")
    if not query:
        roles = list(getattr(profile, "roles", []) or [])
        query = roles[0] if roles else "developer"
    location = str(cfg.get("location") or "")
    if not location:
        locations = list(getattr(profile, "locations", []) or [])
        location = locations[0] if locations else ""
    full_query = f"{query} in {location}" if location else query
    params = {
        "query": full_query,
        "page": 1,
        "num_pages": max(1, int(cfg.get("num_pages", 1))),
        "country": str(cfg.get("country") or "de"),
        "date_posted": str(cfg.get("date_posted") or "month"),
    }
    url = f"{HOSTS[host]}?{urlencode(params)}"
    data = fetch(url, headers=_headers(host, key))
    block = data.get("data") if isinstance(data, dict) else None
    if isinstance(block, dict):  # search-v2: {"data": {"jobs": [...], "cursor": ...}}
        rows = block.get("jobs")
    else:  # legacy /search: {"data": [...]}
        rows = block
    if not isinstance(rows, list):
        raise SourceError("JSearch-Antwort hat kein data.jobs-Feld")
    return [map_job(r) for r in rows if isinstance(r, dict)]
