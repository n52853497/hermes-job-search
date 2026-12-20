"""Lever job boards — public, no auth.

Board URL: https://api.lever.co/v0/postings/<company>?mode=json
``company`` is the slug in ``jobs.lever.co/<company>``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "lever"
API = "https://api.lever.co/v0/postings/{company}?mode=json"


def _date_from_ms(value: Any) -> str:
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=UTC).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return ""


def _salary(raw: dict[str, Any]) -> str:
    rng = raw.get("salaryRange") or {}
    if not isinstance(rng, dict) or not (rng.get("min") or rng.get("max")):
        return ""
    low, high = rng.get("min"), rng.get("max")
    currency = rng.get("currency") or ""
    interval = rng.get("interval") or ""
    parts = [str(x) for x in (low, high) if x not in (None, "")]
    return f"{currency} {'–'.join(parts)} {interval}".strip()


def map_job(company: str, raw: dict[str, Any]) -> dict[str, Any]:
    cats = raw.get("categories") or {}
    location = str(cats.get("location") or "") if isinstance(cats, dict) else ""
    description = raw.get("descriptionPlain") or raw.get("description") or ""
    lists = raw.get("lists") or []
    if isinstance(lists, list) and lists:
        extra = "\n\n".join(
            f"{item.get('text', '')}\n{clean_description(item.get('content', ''))}"
            for item in lists if isinstance(item, dict)
        )
        description = f"{description}\n\n{extra}".strip()
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or ""),
        "url": str(raw.get("hostedUrl") or raw.get("applyUrl") or ""),
        "title": str(raw.get("text") or "").strip(),
        "company": company,
        "location": location.strip(),
        "remote": None,
        "posted_at": _date_from_ms(raw.get("createdAt")),
        "salary": _salary(raw),
        "description": clean_description(description),
    }


def search(company: str, profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    data = fetch(API.format(company=company))
    if not isinstance(data, list):
        raise SourceError(f"Lever-Antwort für {company!r} ist keine Liste")
    limit = int((config or {}).get("max_jobs_per_board", 200))
    return [map_job(company, raw) for raw in data[:limit]]
