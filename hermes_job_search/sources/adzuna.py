"""Adzuna — optional job search API, needs a free app ID and app key.

API: https://api.adzuna.com/v1/api/jobs/de/search/{page}
Key source: https://developer.adzuna.com (free tier). Keys live only in the
local ``config.json``; error messages strip them.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from .base import SourceError, clean_description, http_json

NAME = "adzuna"
API = "https://api.adzuna.com/v1/api/jobs/de/search"


def _terms(profile: Any, cfg: dict[str, Any]) -> list[str]:
    values = cfg.get("was") or []
    if isinstance(values, str):
        values = [values]
    if values:
        return [str(v) for v in values]
    roles = list(getattr(profile, "roles", []) or [])
    return [roles[0]] if roles else ["developer"]


def _where(profile: Any, cfg: dict[str, Any]) -> str:
    if cfg.get("wo"):
        return str(cfg["wo"])
    locations = list(getattr(profile, "locations", []) or [])
    return locations[0] if locations else ""


def map_job(raw: dict[str, Any]) -> dict[str, Any]:
    company = raw.get("company") or {}
    location = raw.get("location") or {}
    if not isinstance(company, dict):
        company = {"display_name": str(company)}
    if not isinstance(location, dict):
        location = {"display_name": str(location)}
    return {
        "source": NAME,
        "source_id": str(raw.get("id") or ""),
        "url": str(raw.get("redirect_url") or ""),
        "title": str(raw.get("title") or "").strip(),
        "company": str(company.get("display_name") or "").strip(),
        "location": str(location.get("display_name") or "").strip(),
        "remote": "remote" in str(raw.get("title") or "").lower()
                  or "homeoffice" in str(raw.get("title") or "").lower(),
        "posted_at": str(raw.get("created") or "")[:10],
        "salary": "",
        "description": clean_description(raw.get("description") or ""),
    }


def _call(url: str, fetch) -> Any:
    try:
        return fetch(url)
    except SourceError as exc:
        msg = str(exc).replace("app_key=", "app_key=<versteckt>&")
        raise SourceError(msg.split("&app_key")[0] + " (Adzuna-Schlüssel verborgen)") from exc


def search(profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    cfg = dict(config or {})
    app_id = str(cfg.get("app_id") or "").strip()
    app_key = str(cfg.get("app_key") or "").strip()
    if not (app_id and app_key):
        raise SourceError("Adzuna ist eingeschaltet, aber app_id/app_key fehlen in config.json")
    size = max(1, min(int(cfg.get("size", 50)), 50))
    pages = max(1, int(cfg.get("max_pages", 1)))
    distance = int(cfg.get("umkreis", 30) or 30)
    out: list[dict[str, Any]] = []
    for what in _terms(profile, cfg):
        for page in range(1, pages + 1):
            params = {
                "app_id": app_id,
                "app_key": app_key,
                "results_per_page": size,
                "what": what,
                "sort_by": "date",
                "max_days_old": int(cfg.get("veroeffentlichtseit", 30) or 30),
            }
            where = _where(profile, cfg)
            if where:
                params["where"] = where
                params["distance"] = distance
            data = _call(f"{API}/{page}?{urlencode(params)}", fetch)
            rows = data.get("results") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise SourceError("Adzuna-Antwort hat kein results-Feld")
            out.extend(map_job(r) for r in rows if isinstance(r, dict))
            if len(rows) < size:
                break
    return out
