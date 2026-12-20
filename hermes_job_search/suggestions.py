"""Onboarding prompts for skills a CV rarely spells out.

A CV lists the tools a person used, not the routine expectations of a job
family: agile ceremonies, version control, CI/CD, automated tests, requirements
work. Those terms decide whether a posting matches, so a fresh profile should
ask for them once instead of silently scoring them as gaps.

The prompts never add anything on their own: they are questions with a
suggested label, answered by the user (CLI interview, dashboard chip click).
"""

from __future__ import annotations

import re
from typing import Any

from .lexicon import skill_terms
from .scoring import contains

# families: which role wording gets which prompt
SOFTWARE = "softwareentwicklung"
DATA = "data"

SUGGESTIONS: list[dict[str, Any]] = [
    {
        "key": "agile",
        "label": "Agile Arbeitsweise (Scrum, Kanban)",
        "terms": ["agile", "scrum", "kanban"],
        "add": ["Agile", "Scrum", "Kanban"],
        "families": [SOFTWARE, DATA],
        "why": "steht selten im Lebenslauf, fast jede Anzeige erwartet es",
    },
    {
        "key": "git",
        "label": "Versionskontrolle mit Git",
        "terms": ["git"],
        "add": ["Git"],
        "families": [SOFTWARE, DATA],
        "why": "meist nur als Werkzeug benutzt, nicht als Skill gelistet",
    },
    {
        "key": "cicd",
        "label": "CI/CD-Pipelines",
        "terms": ["ci/cd", "jenkins", "github actions", "gitlab ci"],
        "add": ["CI/CD"],
        "families": [SOFTWARE],
        "why": "gehört zum Alltag, steht aber oft nur im Projekttext",
    },
    {
        "key": "tests",
        "label": "Automatisierte Tests und Code-Review",
        "terms": ["unit tests", "tdd", "code review", "testing", "junit"],
        "add": ["Unit-Tests", "Code-Review"],
        "families": [SOFTWARE],
        "why": "Qualitätsbegriffe aus dem Arbeitsalltag, nicht aus dem CV",
    },
    {
        "key": "microservices",
        "label": "Microservices und REST-Schnittstellen",
        "terms": ["microservices", "rest", "api"],
        "add": ["Microservices"],
        "families": [SOFTWARE],
        "why": "Architektur-Stichwort, das Anzeigen fast immer nennen",
    },
    {
        "key": "requirements",
        "label": "Anforderungsanalyse",
        "terms": ["anforderungen", "requirements"],
        "add": ["Anforderungsanalyse"],
        "families": [SOFTWARE, DATA],
        "why": "wird vorausgesetzt, steht aber selten im Lebenslauf",
    },
    {
        "key": "data-pipelines",
        "label": "ETL/ELT-Pipelines",
        "terms": ["etl", "elt", "pipeline", "datenpipeline"],
        "add": ["ETL/ELT-Pipelines"],
        "families": [DATA],
        "why": "Kerntätigkeit, oft nur indirekt beschrieben",
    },
]

_FAMILY_HINTS: dict[str, tuple[str, ...]] = {
    SOFTWARE: ("entwickler", "developer", "software", "engineer", "programmier", "backend", "frontend", "fullstack"),
    DATA: ("data", "daten", "analyst", "analytics", "bi ", "machine learning"),
}


def role_families(roles: list[str]) -> list[str]:
    """Job families a profile's role wording belongs to."""
    text = " ".join(roles).lower()
    return [family for family, needles in _FAMILY_HINTS.items() if any(n in text for n in needles)]


def missing_suggestions(profile: Any) -> list[dict[str, Any]]:
    """Prompts whose terms none of the profile's skills (incl. aliases) covers."""
    families = role_families(list(getattr(profile, "roles", []) or []))
    known = skill_terms(list(getattr(profile, "skills", []) or []))
    out: list[dict[str, Any]] = []
    for entry in SUGGESTIONS:
        if entry["families"] and families and not set(entry["families"]) & set(families):
            continue
        covered = any(
            contains(term, k) or contains(k, term)
            for term in entry["terms"] for k in known if k
        )
        if covered:
            continue
        out.append({"key": entry["key"], "label": entry["label"], "add": list(entry["add"]),
                    "why": entry["why"]})
    return out


def add_skills(markdown: str, keys: list[str]) -> tuple[str, list[str]]:
    """Append the chosen suggestions as one bullet under ``## Skills``.

    Returns ``(new_markdown, added_labels)``. Keys already covered by the profile
    are ignored; text without a ``## Skills`` heading is returned unchanged.
    """
    wanted = [e for e in SUGGESTIONS if e["key"] in set(keys)]
    if not wanted:
        return markdown, []
    lines = markdown.split("\n")
    start = -1
    for i, line in enumerate(lines):
        if re.match(r"^##\s+Skills\s*$", line.strip(), re.I):
            start = i
            break
    if start == -1:
        return markdown, []
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"^#{1,2}\s+", lines[i].strip()):
            end = i
            break
    section = "\n".join(lines[start:end])
    additions: list[str] = []
    for entry in wanted:
        for term in entry["add"]:
            # Only the Skills section counts: a word used elsewhere (e.g. "Scrum"
            # in a project description) does not make it a listed skill.
            if not re.search(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", section, re.I):
                additions.append(term)
    if not additions:
        return markdown, []
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    lines.insert(end, "- Weitere Kenntnisse: " + ", ".join(additions))
    return "\n".join(lines), additions
