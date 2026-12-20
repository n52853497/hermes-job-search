"""Jobicy — public remote jobs API, no auth.

API: https://jobicy.com/api/v2/remote-jobs?count=100
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "jobicy"
API = "https://jobicy.com/api/v2/remote-jobs"


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    salary = ""
    low, high = raw.get("annualSalaryMin"), raw.get("annualSalaryMax")
    if low or high:
        currency = raw.get("salaryCurrency") or "USD"
        salary = f"{currency} {'–'.join(str(x) for x in (low, high) if x)} / year".strip()
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or ""),
        "url": str(raw.get("url") or ""),
        "title": str(raw.get("jobTitle") or "").strip(),
        "company": str(raw.get("companyName") or "").strip(),
        "location": str(raw.get("jobGeo") or "Remote").strip(),
        "remote": True,
        "posted_at": str(raw.get("pubDate") or "")[:10],
        "salary": salary,
        "description": clean_description(raw.get("jobDescription") or raw.get("jobExcerpt") or ""),
    }


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    limit = int(cfg.get("max_jobs_per_board", 200))
    count = min(int(cfg.get("count", limit)), 100)
    data = fetch(f"{API}?count={count}")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise SourceError("Jobicy-Antwort hat kein jobs-Feld")
    return [map_job(raw) for raw in data["jobs"] if isinstance(raw, dict)][:limit]
