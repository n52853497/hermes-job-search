"""Heuristic detector for staffing / recruiting agency postings.

Only clearly agency-typical wording is matched, so product companies that merely
talk about their customers are not filtered. Controlled by the optional
``scan.exclude_agencies`` setting (surfaced as a toggle in the dashboard).
"""

from __future__ import annotations

import re
from typing import Any

_COMPANY_RE = re.compile(
    r"(?:personal(?:vermittlung|beratung|überlassung|ueberlassung|gestellung|leasing|management|werk|service)"
    r"|arbeitnehmerüberlassung|arbeitnehmerueberlassung|zeitarbeit|leiharbeit"
    r"|arbeitsvermittlung|jobvermittlung|jobbörse|jobboerse|jobagentur|vermittlungsgesellschaft"
    r"|\bvermittlung(?:sgesellschaft|sagentur|sbüro)?\b"
    r"|\brecruit(?:ing|ment)?\b|headhunter|head\s*hunt|staffing|employment\s+(?:services|agency)"
    r"|talent\s+(?:acquisition|solutions?|pool)|jobservice|job\s*service"
    r"|\bhays\b|\brandstad\b|\badecco\b|\bmanpower\b|amadeus\s+fire|\bsolcom\b|\bgulp\b"
    r"|\bferchau\b|\bexpertum\b|\bdis\s+ag\b|\bsdi\s+gruppe\b|\betengo\b|\bworknow\b|\bzenjob\b)",
    re.I,
)

_TEXT_RE = re.compile(
    r"(?:arbeitnehmerüberlassung|arbeitnehmerueberlassung|personalüberlassung|personalueberlassung"
    r"|zeitarbeit|leiharbeit|personalleasing|personalgestellung|überlassung von arbeitskräften"
    r"|zur überlassung|wir überlassen|verleih von arbeitskräften"
    r"|personalvermittlung|personalberatung|direktvermittlung|arbeitsvermittlung"
    r"|unser(?:e)?\s+mandant|kundenunternehmen"
    r"|(?:unser|für unseren)\s+kunde\w*\s+(?:ist|sucht)"
    r"|(?:bei|für)\s+unserem\s+(?:mandanten|kunden)"
    r"|(?:einstellung|festanstellung)\s+(?:erfolgt\s+)?(?:durch|bei)\s+unserem\s+(?:mandanten|kunden)"
    r"|tarifvertrag\s+der\s+zeitarbeit|staffing\s+(?:agentur|agency)|employment\s+agency"
    r"|recruitment\s+agency)",
    re.I,
)


_NEGATION_RE = re.compile(
    r"(?:nicht|kein(?:e|en|em|er|es)?|ohne)\b[^.!?\n]{0,50}$", re.I,
)


def _negated(text: str, start: int) -> bool:
    return bool(_NEGATION_RE.search(text[max(0, start - 70):start]))


def agency_reason(job: dict[str, Any]) -> str | None:
    """Return the matched agency marker, or None when the posting looks direct."""
    company = str(job.get("company") or "")
    match = _COMPANY_RE.search(company)
    if match:
        return f"Firma: {match.group(0).strip()}"
    for field in ("title", "description"):
        text = str(job.get(field) or "")
        for match in _TEXT_RE.finditer(text):
            if _negated(text, match.start()):
                continue  # e.g. "wird nicht im Rahmen einer Personalvermittlung besetzt"
            return f"{field}: {match.group(0).strip()}"
    return None


def is_agency(job: dict[str, Any]) -> bool:
    return agency_reason(job) is not None
