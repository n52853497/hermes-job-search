"""Personio — public XML career feeds per company, no auth.

Feed: https://<slug>.jobs.personio.de/xml
Posting URL: https://<slug>.jobs.personio.de/job/<id>
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from .base import SourceError, clean_description, http_text

NAME = "personio"
FEED = "https://{slug}.jobs.personio.de/xml"


def _child_text(node: ET.Element, name: str) -> str:
    for child in node:
        if child.tag.rsplit("}", 1)[-1].lower() == name:
            parts: list[str] = []
            for sub in child.iter():
                if sub.text and sub.text.strip():
                    parts.append(sub.text.strip())
            return "\n".join(dict.fromkeys(parts))
    return ""


def parse_feed(slug: str, xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SourceError(f"Personio-Feed für {slug!r} ist kein gültiges XML: {exc}") from exc
    jobs: list[dict[str, Any]] = []
    for pos in root.iter():
        if pos.tag.rsplit("}", 1)[-1].lower() != "position":
            continue
        pid = _child_text(pos, "id")
        title = _child_text(pos, "name")
        if not title:
            continue
        office = _child_text(pos, "office")
        created = _child_text(pos, "createdat")
        description = "\n".join(
            part for part in (
                _child_text(pos, "jobdescription"),
                _child_text(pos, "profile"),
                _child_text(pos, "tasks"),
                _child_text(pos, "requirements"),
            ) if part
        )
        jobs.append({
            "source": NAME,
            "source_id": pid,
            "url": f"https://{slug}.jobs.personio.de/job/{pid}" if pid else "",
            "title": title.strip(),
            "company": _child_text(pos, "subcompany") or slug,
            "location": office,
            "remote": True if re.search(r"\bremote\b", office, re.I) else None,
            "posted_at": created[:10],
            "salary": "",
            "description": clean_description(description),
        })
    return jobs


def search(slug: str, profile: Any = None, config: dict[str, Any] | None = None,
           fetch=http_text) -> list[dict[str, Any]]:
    xml_text = fetch(FEED.format(slug=slug))
    limit = int((config or {}).get("max_jobs_per_board", 200))
    return parse_feed(slug, xml_text)[:limit]
