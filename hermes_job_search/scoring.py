"""Deterministic, explainable scoring of a posting against the profile.

The score is a baseline (1.0–5.0, half steps) computed from word-boundary term
matches — no model, no token cost. It never hides its reasoning: ``reasons``
says what matched, ``gaps`` names skill-lexicon terms the posting mentions that
the profile does not cover. An agent may replace the baseline with a considered
judgment via ``Store.save_score(..., scorer="agent")``; the score is stored with
its scorer so the two never blur.
"""

from __future__ import annotations

import re
from typing import Any

from .lexicon import SKILL_ALIASES, gap_terms, skill_terms

VERDICT_APPLY = "apply"
VERDICT_CONSIDER = "consider"
VERDICT_SKIP = "skip"


def contains(term: str, text: str) -> bool:
    t = (term or "").strip().lower()
    if not t:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])"
    return re.search(pattern, (text or "").lower()) is not None


def verdict_for(score: float) -> str:
    if score >= 4.0:
        return VERDICT_APPLY
    if score >= 3.0:
        return VERDICT_CONSIDER
    return VERDICT_SKIP


def score_job(job: dict[str, Any], profile: Any, lexicon: list[str] | None = None) -> dict[str, Any]:
    """Return ``{"score", "verdict", "reasons", "gaps"}`` for one job dict."""
    title = str(job.get("title") or "")
    description = str(job.get("description") or "")
    text = f"{title}\n{description}".lower()
    title_lower = title.lower()

    excluded = [term for term in profile.excluded if contains(term, text)]
    if excluded:
        return {
            "score": 1.0,
            "verdict": VERDICT_SKIP,
            "reasons": ["Ausschlussbegriff: " + ", ".join(excluded)],
            "gaps": [],
        }

    reasons: list[str] = []

    title_roles = [r for r in profile.roles if contains(r, title_lower)]
    body_roles = [r for r in profile.roles if r not in title_roles and contains(r, text)]
    if title_roles:
        title_match = 1.0
        reasons.append("Titel passt zur Rolle: " + ", ".join(title_roles))
    elif body_roles:
        title_match = 0.5
        reasons.append("Rolle im Text erwähnt: " + ", ".join(body_roles))
    else:
        title_match = 0.0
        reasons.append("Keine Profilrolle im Titel oder Text")

    skill_hits = [
        s for s in profile.skills
        if any(contains(term, text) for term in [s, *SKILL_ALIASES.get(s.lower(), [])])
    ]
    skill_ratio = min(1.0, len(skill_hits) / 6.0)
    if skill_hits:
        shown = ", ".join(skill_hits[:8])
        more = f" (+{len(skill_hits) - 8})" if len(skill_hits) > 8 else ""
        reasons.append(f"{len(skill_hits)} Skill-Treffer: {shown}{more}")
    else:
        reasons.append("Keine Profil-Skills im Text")

    remote = job.get("remote")
    location = str(job.get("location") or "")
    location_ok = False
    if remote is True:
        if getattr(profile, "remote_ok", True) or getattr(profile, "hybrid_ok", False):
            location_ok = True
            reasons.append("Posting ist remote")
        else:
            reasons.append("Posting ist remote, Profil erlaubt kein Remote")
    elif location and any(contains(loc, location) or contains(location, loc) for loc in profile.locations):
        location_ok = True
        reasons.append(f"Standort passt: {location}")
    elif not location:
        reasons.append("Kein Standort angegeben")

    gaps = gap_terms(f"{title}\n{description}", skill_terms(profile.skills), lexicon)
    gap_penalty = min(1.0, 0.15 * len(gaps))
    if gaps:
        reasons.append(f"{len(gaps)} Lücke(n): " + ", ".join(gaps[:5]))

    raw = 1.0 + 2.0 * skill_ratio + 1.0 * title_match + (0.5 if location_ok else 0.0) - gap_penalty
    score = max(1.0, min(5.0, round(raw * 2) / 2))
    return {"score": score, "verdict": verdict_for(score), "reasons": reasons, "gaps": gaps[:12]}
