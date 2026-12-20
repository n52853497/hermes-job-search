"""Bundesagentur für Arbeit job search (Germany).

Unofficial endpoint used by the BA's own web search, with the public client id
``jobboerse-jobsuche``. The BA's terms of use do not allow automated access and
there is no SLA: this source is opt-in (``sources.arbeitsagentur.enabled``) and
can stop working at any time. Search: ``pc/v6/jobs``; details:
``pc/v4/jobdetails/<base64(referenznummer)>``.
"""

from __future__ import annotations

import base64
import urllib.parse
from typing import Any

from .base import SourceError, clean_description, http_json

NAME = "arbeitsagentur"
BASE = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
HEADERS = {"X-API-Key": "jobboerse-jobsuche"}


def _location(item: dict[str, Any]) -> str:
    places: list[str] = []
    for loc in item.get("stellenlokationen") or []:
        ort = ((loc or {}).get("adresse") or {}).get("ort") or ""
        if ort and ort not in places:
            places.append(ort)
    return " / ".join(places[:2])


def _salary(item: dict[str, Any]) -> str:
    low, high = item.get("gehaltsspanneVon"), item.get("gehaltsspanneBis")
    if low is None and high is None:
        return ""
    parts = [str(int(x)) for x in (low, high) if x not in (None, "")]
    return "EUR " + "–".join(parts)


def map_item(item: dict[str, Any]) -> dict[str, Any]:
    ref = str(item.get("referenznummer") or "")
    url = str(item.get("externeURL") or "")
    if not url and ref:
        url = f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}"
    return {
        "source": NAME,
        "source_id": ref,
        "url": url,
        "title": str(item.get("stellenangebotsTitel") or "").strip(),
        "company": str(item.get("firma") or "").strip(),
        "location": _location(item),
        "remote": bool(item.get("homeofficemoeglich")) if item.get("homeofficemoeglich") is not None else None,
        "posted_at": str(item.get("datumErsteVeroeffentlichung") or "")[:10],
        "salary": _salary(item),
        "description": "",
    }


def search(entry: dict[str, Any], profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_json) -> list[dict[str, Any]]:
    keywords = list(entry.get("was") or [])
    if not keywords:
        keywords = list(getattr(profile, "roles", []) or [])
    if not keywords:
        raise SourceError("Arbeitsagentur: kein Suchbegriff (sources.arbeitsagentur.was oder ## Rollen im Profil)")

    size = int(entry.get("size") or 100)
    pages = max(1, int(entry.get("max_pages") or 1))
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    for keyword in keywords[:5]:
        for page in range(1, pages + 1):
            params: list[tuple[str, str]] = [
                ("was", str(keyword)),
                ("angebotsart", str(entry.get("angebotsart") or 1)),
                ("page", str(page)),
                ("size", str(size)),
            ]
            if entry.get("wo"):
                params.append(("wo", str(entry["wo"])))
                if entry.get("umkreis"):
                    params.append(("umkreis", str(entry["umkreis"])))
            if entry.get("veroeffentlichtseit"):
                params.append(("veroeffentlichtseit", str(entry["veroeffentlichtseit"])))
            url = f"{BASE}/pc/v6/jobs?{urllib.parse.urlencode(params)}"
            data = fetch(url, headers=HEADERS)
            if not isinstance(data, dict):
                raise SourceError("Arbeitsagentur-Antwort ist kein Objekt")
            items = data.get("ergebnisliste") or []
            for item in items:
                job = map_item(item)
                key = job["source_id"] or job["url"]
                if key and key not in seen:
                    seen.add(key)
                    out.append(job)
            total = int(data.get("maxErgebnisse") or 0)
            if len(items) < size or page * size >= total:
                break
    return out


def detail(reference: str, fetch=http_json, max_chars: int = 12000) -> str:
    """Plain-text description for one posting (empty string when unavailable)."""
    if not reference:
        return ""
    token = base64.urlsafe_b64encode(reference.encode("utf-8")).decode("ascii").rstrip("=")
    data = fetch(f"{BASE}/pc/v4/jobdetails/{token}", headers=HEADERS)
    if not isinstance(data, dict):
        return ""
    return clean_description(data.get("stellenangebotsBeschreibung") or "", max_chars=max_chars)
