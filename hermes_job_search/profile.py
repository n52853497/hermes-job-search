"""Parse ``profile.md`` — the single human-authored source of facts.

Layout (headings are matched case-insensitively, German and English):

    # Profil

    ## Name
    ...

    ## Kontakt
    - E-Mail: ...
    - Telefon: ...

    ## Rollen
    - data engineer
    - platform engineer

    ## Skills
    - Programmiersprachen: Python, SQL, TypeScript
    - Infrastruktur: Docker, Kubernetes, Terraform

    ## Standorte
    - Hamburg
    - remote: ja        (ja/nein; "hybrid" setzt hybrid: ja)
    - hybrid: ja
    - umkreis: 50 um Hamburg

    ## Ausschluss
    - Sales

    ## Zusammenfassung
    free text

    ## Erfahrung
    ### Senior Engineer — Firma (2021–2024)
    - bullet
    - bullet

    ## Ausbildung
    - bullet

    ## Sprachen
    - Deutsch (Muttersprache)

Nothing in this file is ever invented by the tool: scoring and generated
documents only use what the profile states.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

SECTION_ALIASES = {
    "name": "name",
    "kontakt": "contact",
    "contact": "contact",
    "rollen": "roles",
    "roles": "roles",
    "zielrollen": "roles",
    "skills": "skills",
    "fähigkeiten": "skills",
    "faehigkeiten": "skills",
    "kompetenzen": "skills",
    "standorte": "locations",
    "locations": "locations",
    "ausschluss": "exclude",
    "exclude": "exclude",
    "zusammenfassung": "summary",
    "summary": "summary",
    "erfahrung": "experience",
    "experience": "experience",
    "ausbildung": "education",
    "education": "education",
    "sprachen": "languages",
    "languages": "languages",
    "projekte": "projects",
    "projects": "projects",
}

_TRUE = {"ja", "j", "yes", "true", "y", "1"}
_FALSE = {"nein", "n", "no", "false", "0"}


@dataclass
class Experience:
    title: str
    company: str = ""
    period: str = ""
    bullets: list[str] = field(default_factory=list)


@dataclass
class Profile:
    name: str = ""
    contact: dict[str, str] = field(default_factory=dict)
    roles: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    skill_groups: list[tuple[str, list[str]]] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    remote_ok: bool = False
    hybrid_ok: bool = False
    radius_km: int | None = None
    radius_origin: str = ""

    def radius_center(self) -> str:
        """City the radius is measured from: explicit ``um X`` or the first location."""
        return self.radius_origin or (self.locations[0] if self.locations else "")
    excluded: list[str] = field(default_factory=list)
    summary: str = ""
    experience: list[Experience] = field(default_factory=list)
    education: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)

    def skill_terms(self) -> list[str]:
        return [s.lower() for s in self.skills if s.strip()]

    def role_terms(self) -> list[str]:
        return [r.lower() for r in self.roles if r.strip()]

    def all_terms(self) -> list[str]:
        seen: dict[str, None] = {}
        for term in self.role_terms() + self.skill_terms():
            seen.setdefault(term, None)
        return list(seen)

    def experience_bullets(self) -> list[tuple[str, str]]:
        """``(context, bullet)`` pairs; context is ``title @ company``."""
        out: list[tuple[str, str]] = []
        for exp in self.experience:
            ctx = " @ ".join(part for part in (exp.title, exp.company) if part)
            for bullet in exp.bullets:
                out.append((ctx, bullet))
        return out


def _split_skills(line: str) -> tuple[str, list[str]]:
    """``"Kategorie: a, b"`` → ``("Kategorie", ["a", "b"])``; plain list → ``("", [...])``."""
    label = ""
    body = line
    if ":" in line:
        head, _, tail = line.partition(":")
        # A short head before the colon is a group label ("Infrastruktur: Docker, ...").
        if head.strip() and len(head.strip()) <= 30:
            label, body = head.strip(), tail
    items = [part.strip() for part in re.split(r"[,;]", body) if part.strip()]
    return label, items


def _heading(line: str) -> tuple[int, str] | None:
    m = re.match(r"^(#{1,3})\s+(.*\S)\s*$", line)
    if not m:
        return None
    return len(m.group(1)), m.group(2).strip()


def parse_profile(text: str) -> Profile:
    profile = Profile()
    section: str | None = None
    current_exp: Experience | None = None
    summary_lines: list[str] = []
    hybrid_flag: bool | None = None
    remote_hybrid = False

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()

        heading = _heading(stripped)
        if heading:
            level, name = heading
            key = SECTION_ALIASES.get(name.lower())
            if level <= 2:
                section = key if key else None
                current_exp = None
                continue
            if level == 3:
                if section == "experience":
                    parts = re.split(r"\s+[—–|]\s+", name, maxsplit=1)
                    title = parts[0].strip()
                    rest = parts[1] if len(parts) > 1 else ""
                    company, period = rest, ""
                    m = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", rest)
                    if m:
                        company, period = m.group(1).strip(), m.group(2).strip()
                    current_exp = Experience(title=title, company=company, period=period)
                    profile.experience.append(current_exp)
                elif section == "projects":
                    profile.projects.append(name)
                continue

        if not stripped:
            continue

        if section == "name":
            if not profile.name:
                profile.name = stripped
        elif section == "contact":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if ":" in body:
                key, _, value = body.partition(":")
                profile.contact[key.strip()] = value.strip()
        elif section == "roles":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if body:
                profile.roles.append(body)
        elif section == "skills":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if body:
                label, items = _split_skills(body)
                for item in items:
                    if item not in profile.skills:
                        profile.skills.append(item)
                profile.skill_groups.append((label, items))
        elif section == "locations":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if not body:
                continue
            key, _, value = body.partition(":")
            key = key.strip().lower()
            value = value.strip().lower()
            if key in {"remote", "homeoffice"}:
                if "hybrid" in value:
                    remote_hybrid = True
                else:
                    profile.remote_ok = value in _TRUE or value == ""
            elif key == "hybrid":
                hybrid_flag = value in _TRUE or value == ""
            elif key == "umkreis":
                m = re.search(r"\d+", value)
                profile.radius_km = int(m.group(0)) if m else None
                origin = re.split(r"\b(?:um|ab|von|rund)\b", value, maxsplit=1)[1].strip() if re.search(r"\b(?:um|ab|von|rund)\b", value) else ""
                profile.radius_origin = origin.title() if origin else ""
            elif body.lower() in _TRUE:
                profile.remote_ok = True
            else:
                profile.locations.append(body)
        elif section == "exclude":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if body:
                profile.excluded.append(body)
        elif section == "summary":
            summary_lines.append(stripped)
        elif section == "experience":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if current_exp is None:
                # Experience text before any ### entry: keep as an untitled entry.
                current_exp = Experience(title="")
                profile.experience.append(current_exp)
            if body:
                current_exp.bullets.append(body)
        elif section == "education":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if body:
                profile.education.append(body)
        elif section == "languages":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if body:
                profile.languages.append(body)
        elif section == "projects":
            body = stripped[2:].strip() if stripped.startswith(("-", "*")) else stripped
            if body:
                profile.projects.append(body)
        elif section is None and not profile.summary and profile.name and not stripped.startswith("#"):
            # Text right under "# Profil" before any section: treat as summary.
            summary_lines.append(stripped)

    profile.summary = "\n".join(summary_lines).strip()
    profile.hybrid_ok = bool(hybrid_flag) if hybrid_flag is not None else remote_hybrid
    return profile


def load_profile(home: Path) -> Profile | None:
    path = home / "profile.md"
    if not path.exists():
        return None
    return parse_profile(path.read_text(encoding="utf-8"))


TEMPLATE = """# Profil

## Name
Vor- und Nachname

## Kontakt
- E-Mail: du@example.com
- Telefon: +49 ...
- Ort: Hamburg
- LinkedIn: https://www.linkedin.com/in/...

## Rollen
- data engineer
- platform engineer

## Skills
- Programmiersprachen: Python, SQL, TypeScript
- Infrastruktur: Docker, Kubernetes, Terraform
- Daten: PostgreSQL, dbt, Airflow

## Standorte
- Hamburg
- remote: ja
- hybrid: ja
- umkreis: 50 um Hamburg

## Ausschluss
- Sales
- Leiharbeit

## Zusammenfassung
Zwei bis drei Sätze: was du machst, welche Schwerpunkte, was du suchst.

## Erfahrung
### Senior Data Engineer — Beispiel GmbH (2021–2024)
- Aufgabe und Ergebnis in einem Satz, mit konkretem Werkzeug
- Zweite Station: was du gebaut oder verantwortet hast

### Data Engineer — Andere AG (2018–2021)
- ...

## Ausbildung
- M.Sc. Informatik, Universität X (2018)

## Sprachen
- Deutsch (Muttersprache)
- Englisch (fließend)

## Projekte
### Open-Source-Projekt
- Ein Satz, was es tut und dein Anteil
"""
