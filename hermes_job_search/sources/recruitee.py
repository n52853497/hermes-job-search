"""Recruitee — public offers API per company, no auth.

Board: https://<slug>.recruitee.com
API:   https://<slug>.recruitee.com/api/offers/
"""

from __future__ import annotations

from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "recruitee"
API = "https://{slug}.recruitee.com/api/offers/"


def map_job(slug: str, raw: dict[str, Any]) -> dict[str, Any]:
    location = str(raw.get("location") or raw.get("city") or "").strip()
    description = "\n\n".join(
        part for part in (clean_description(raw.get("description")),
                          clean_description(raw.get("requirements"))) if part
    )
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or raw.get("careers_offer_id") or ""),
        "url": str(raw.get("careers_url") or raw.get("url") or ""),
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("company_name") or slug).strip(),
        "location": location,
        "remote": bool(raw.get("remote")) if raw.get("remote") is not None else None,
        "posted_at": str(raw.get("created_at") or raw.get("published_at") or "")[:10],
        "salary": str((raw.get("salary") or {}).get("description", "") if isinstance(raw.get("salary"), dict) else ""),
        "description": description,
    }


def search(slug: str, profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    data = fetch(API.format(slug=slug))
    if not isinstance(data, dict) or not isinstance(data.get("offers"), list):
        raise SourceError(f"Recruitee-Antwort für {slug!r} hat kein offers-Feld")
    limit = int((config or {}).get("max_jobs_per_board", 200))
    return [map_job(slug, raw) for raw in data["offers"] if isinstance(raw, dict)][:limit]
