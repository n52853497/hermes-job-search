"""FreeHire — keyless public API for IT jobs crawled from company career pages.

API: https://freehire.me/api/v1/jobs/search (OpenAPI at /openapi.yaml)
No key needed for personal use (300 requests/minute per IP). A key adds budget.
The search result carries a truncated description; ``detail(slug)`` reads the
full text for a new posting.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from .base import SourceError, clean_description, http_json

NAME = "freehire"
API = "https://freehire.me/api/v1"


def _query(profile: Any, cfg: dict[str, Any]) -> str:
    if cfg.get("q"):
        return str(cfg["q"])
    roles = list(getattr(profile, "roles", []) or [])
    return roles[0] if roles else "developer"


def _cities(profile: Any, cfg: dict[str, Any]) -> list[str]:
    if cfg.get("cities"):
        return [str(c) for c in cfg["cities"]]
    locations = list(getattr(profile, "locations", []) or [])
    return [locations[0]] if locations else []


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    slug = str(raw.get("public_slug") or "")
    url = str(raw.get("apply_url") or raw.get("url") or "")
    if not url and slug:
        url = f"https://freehire.me/jobs/{slug}"
    work_mode = (raw.get("work_mode") or "").lower()
    description = clean_description(raw.get("description") or "")
    if raw.get("skills"):
        description = (description + "\n\nSkills: " + ", ".join(str(s) for s in raw["skills"])).strip()
    return {
        "source": NAME,
        "source_id": slug,
        "url": url,
        "title": str(raw.get("title") or "").strip(),
        "company": str(raw.get("company") or "").strip(),
        "location": str(raw.get("location") or "").strip(),
        "remote": work_mode == "remote",
        "posted_at": str(raw.get("posted_at") or raw.get("created_at") or "")[:10],
        "description": description,
    }


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    limit = max(1, min(int(cfg.get("limit", 50)), 100))
    params: list[tuple[str, str]] = [
        ("q", _query(profile, cfg)),
        ("limit", str(limit)),
        ("sort", "posted_at"),
    ]
    days = int(cfg.get("posted_within_days") or 0)
    if days > 0:
        params.append(("posted_within_days", str(days)))
    for city in _cities(profile, cfg):
        params.append(("cities", city))
    data = fetch(f"{API}/jobs/search?{urlencode(params)}")
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise SourceError("FreeHire-Antwort hat kein data-Feld")
    return [map_job(raw) for raw in data["data"] if isinstance(raw, dict)][:limit]


def detail(slug: str, fetch=http_json, max_chars: int = 12000) -> str:
    """Full plain-text description of one posting."""
    data = fetch(f"{API}/jobs/{slug}")
    job = data.get("data", data) if isinstance(data, dict) else {}
    if isinstance(job, dict) and isinstance(job.get("job"), dict):
        job = job["job"]
    if not isinstance(job, dict):
        raise SourceError("FreeHire-Detailantwort ohne Job")
    return clean_description(job.get("description") or "", max_chars=max_chars)
