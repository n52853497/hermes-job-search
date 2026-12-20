"""SmartRecruiters — public postings API per company, no auth.

Board: https://jobs.smartrecruiters.com/<slug>
API:   https://api.smartrecruiters.com/v1/companies/<slug>/postings?limit=100
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, http_json

NAME = "smartrecruiters"
API = "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"


def map_job(slug: str, raw: dict[str, Any]) -> dict[str, Any]:
    loc = raw.get("location") or {}
    city = str(loc.get("city") or "") if isinstance(loc, dict) else ""
    country = str(loc.get("country") or "") if isinstance(loc, dict) else ""
    location = ", ".join(part for part in (city, country) if part)
    company = raw.get("company") or {}
    jid = str(raw.get("id") or raw.get("uuid") or "")
    return {
        "source": NAME,
        "source_id": jid,
        "url": str(raw.get("ref") or f"https://jobs.smartrecruiters.com/{slug}/{jid}"),
        "title": str(raw.get("name") or "").strip(),
        "company": str(company.get("name") if isinstance(company, dict) else company or slug).strip(),
        "location": location,
        "remote": bool(loc.get("remote")) if isinstance(loc, dict) and loc.get("remote") is not None else None,
        "posted_at": str(raw.get("releasedDate") or "")[:10],
        "salary": "",
        "description": "",
    }


def search(slug: str, profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    data = fetch(API.format(slug=slug))
    if not isinstance(data, dict) or not isinstance(data.get("content"), list):
        raise SourceError(f"SmartRecruiters-Antwort für {slug!r} hat kein content-Feld")
    limit = int((config or {}).get("max_jobs_per_board", 200))
    return [map_job(slug, raw) for raw in data["content"] if isinstance(raw, dict)][:limit]
