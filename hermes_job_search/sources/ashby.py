"""Ashby job boards — public, no auth.

Board URL: https://api.ashbyhq.com/posting-api/job-board/<org>?includeCompensation=true
``org`` is the slug in ``jobs.ashbyhq.com/<org>``.
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "ashby"
API = "https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true"


def map_job(org: str, raw: dict[str, Any]) -> dict[str, Any]:
    comp = raw.get("compensation") or {}
    salary = ""
    if isinstance(comp, dict):
        salary = str(comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary") or "")
    description = raw.get("descriptionPlain") or raw.get("descriptionHtml") or ""
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or ""),
        "url": str(raw.get("jobUrl") or ""),
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("company") or org).strip(),
        "location": str(raw.get("location") or "").strip(),
        "remote": bool(raw.get("isRemote")) if raw.get("isRemote") is not None else None,
        "posted_at": str(raw.get("publishedAt") or "")[:10],
        "salary": salary,
        "description": clean_description(description),
    }


def search(org: str, profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    data = fetch(API.format(org=org))
    if not isinstance(data, dict) or "jobs" not in data:
        raise SourceError(f"Ashby-Antwort für {org!r} hat kein jobs-Feld")
    limit = int((config or {}).get("max_jobs_per_board", 200))
    jobs = data.get("jobs") or []
    return [map_job(org, raw) for raw in jobs[:limit]]
