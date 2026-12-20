"""CV (résumé) import: extract text from a PDF/DOCX/text file and draft ``profile.md``.

The draft is built by heuristics from the CV text only — no fact is invented.
Anything the heuristic could not fill stays empty (marked in the returned
``hints``) so the user reviews and saves it in the dashboard or via the CLI.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".txt", ".md", ".rtf"}
MAX_CV_BYTES = 10 * 1024 * 1024

_CV_SECTIONS: dict[str, set[str]] = {
    "summary": {"profil", "kurzprofil", "profil und schwerpunkte", "zusammenfassung", "summary", "about me", "about",
                "berufliches profil", "professional profile", "profile", "karriereprofil", "objective"},
    "experience": {"berufserfahrung", "erfahrung", "experience", "work experience", "professional experience",
                   "beruflicher werdegang", "werdegang", "employment", "employment history", "work history",
                   "berufspraxis", "praxis"},
    "education": {"ausbildung", "studium", "bildung", "education", "academic background",
                  "ausbildung und studium"},
    "skills": {"kenntnisse", "skills", "fachkenntnisse", "technische kenntnisse", "kompetenzen",
               "it-kenntnisse", "fähigkeiten", "technologies", "tools", "skills & tools", "technologien"},
    "languages": {"sprachen", "languages", "sprachkenntnisse"},
    "projects": {"projekte", "projects", "projekterfahrung"},
    "contact": {"kontakt", "contact", "persönliche daten", "personal details", "persönliches", "kontaktdaten"},
}
_SECTION_LOOKUP: dict[str, str] = {name: key for key, names in _CV_SECTIONS.items() for name in names}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s()/-]{6,}\d)")
_LINK_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin|xing|github)\.com/[^\s,;)]+", re.I)
_PLZ_RE = re.compile(r"\b\d{5}\s+([A-ZÄÖÜ][A-Za-zÄÖÜäöüß.-]+(?:\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß.-]+)?)")
_MONTH = (r"(?:Jan(?:uar)?|Feb(?:ruar)?|Mär(?:z)?|Mrz|Apr(?:il)?|Mai|Jun(?:i)?|Jul(?:i)?|Aug(?:ust)?|"
          r"Sep(?:t(?:ember)?)?|Okt(?:ober)?|Nov(?:ember)?|Dez(?:ember)?|"
          r"January|February|March|April|May|June|July|August|September|October|November|December)")
_DATE_POINT = rf"(?:{_MONTH}\.?\s+)?(?:(?:(?:0?[1-9]|1[0-2])/(?:19|20)\d{{2}})|(?:19|20)\d{{2}})"
_DATE_END = rf"(?:{_DATE_POINT}|heute|present|today|aktuell|current|now|laufend)"
_DATE_RE = re.compile(rf"({_DATE_POINT})\s*(?:-|–|—|bis|to|until)\s*({_DATE_END})", re.I)
_SPLIT_RE = re.compile(r"\s+(?:[—–|·•-]|at|bei|@)\s+", re.I)
_BULLET_CHARS = "•●▪◦·*-–— \t"
_CONNECTORS = {"in", "im", "mit", "und", "oder", "der", "die", "das", "dem", "den", "des", "für", "von", "zu",
               "zur", "zum", "am", "auf", "an", "bei", "aus", "and", "or", "the", "with", "for", "to", "of"}

_KNOWN_SKILLS = (
    "Python", "SQL", "TypeScript", "JavaScript", "Java", "Go", "Rust", "C++", "C#", "Scala", "Kotlin",
    "dbt", "Airflow", "Spark", "Kafka", "Databricks", "Snowflake", "BigQuery", "PostgreSQL", "MySQL",
    "MongoDB", "Redis", "Elasticsearch", "Docker", "Kubernetes", "Terraform", "Ansible", "Helm", "AWS",
    "Azure", "GCP", "Git", "GitHub Actions", "GitLab CI", "Jenkins", "Linux", "React", "Node.js",
    "FastAPI", "Django", "Flask", "Pandas", "PyTorch", "TensorFlow", "MLflow",
)


def _pdf_text(path: Path) -> str:
    exe = shutil.which("pdftotext")
    if not exe:
        raise ValueError("pdftotext not installed — cannot read PDF CVs; convert to .txt/.docx")
    proc = subprocess.run([exe, "-layout", "-q", str(path), "-"], capture_output=True, timeout=60)
    if proc.returncode != 0:
        raise ValueError(f"pdftotext failed: {proc.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return proc.stdout.decode("utf-8", "replace")


def _docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("invalid .docx file") from exc
    root = ElementTree.fromstring(xml)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    lines: list[str] = []
    for para in root.iter(f"{ns}p"):
        parts = [node.text or "" for node in para.iter(f"{ns}t")]
        text = "".join(parts).strip()
        if text:
            lines.append(text)
    return "\n".join(lines)


def _plain_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def extract_cv_text(path: Path) -> str:
    """Plain text from a CV file. Raises ``ValueError`` for unsupported/unreadable input."""
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"unsupported file type '{suffix}' (allowed: {', '.join(sorted(SUPPORTED_SUFFIXES))})")
    if suffix == ".pdf":
        text = _pdf_text(path)
    elif suffix == ".docx":
        text = _docx_text(path)
    else:
        text = _plain_text(path)
    text = re.sub(r"\r\n?", "\n", text).replace("\x0c", "\n")
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(lines).strip()


def _section_of(line: str) -> str | None:
    candidate = line.strip().strip(":").strip()
    if len(candidate) > 60 or candidate.startswith(("-", "*", "•")):
        return None
    candidate = candidate.lstrip("#").strip().lower()
    candidate = re.sub(r"\s+", " ", candidate)
    candidate = re.sub(r"\s*[:\-–—]\s*$", "", candidate)
    return _SECTION_LOOKUP.get(candidate)


def _clean(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip().lstrip(_BULLET_CHARS).strip())


def _continues(prev: str, cur: str) -> bool:
    """Line-wrap heuristic: does ``cur`` continue the sentence in ``prev``?"""
    if prev.endswith(("-", ",")):
        return True
    last_word = re.search(r"([A-Za-zÄÖÜäöüß]+)\.?\s*$", prev)
    if last_word and last_word.group(1).lower() in _CONNECTORS:
        return True
    return bool(cur[:1].islower())


def _join_wrapped(raw_lines: list[str]) -> list[str]:
    """Merge PDF line wraps back into one line per bullet/entry (keeps inner spacing)."""
    merged: list[str] = []
    for raw in raw_lines:
        stripped = raw.strip()
        if not stripped:
            continue
        if merged and _continues(merged[-1], stripped):
            merged[-1] = merged[-1] + (stripped if merged[-1].endswith("-") else " " + stripped)
            continue
        merged.append(stripped)
    return merged


def _split_title_company(text: str) -> tuple[str, str]:
    parts = [p.strip() for p in _SPLIT_RE.split(text, maxsplit=1) if p.strip()]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[1]


def _city_from_contact_lines(nonempty: list[str]) -> str:
    """Last capitalised plain-word token on a header/contact line (``… · Hamburg``)."""
    city = ""
    for line in nonempty[:8]:
        if not ("@" in line or _PHONE_RE.search(line) or "http" in line.lower() or "linkedin" in line.lower()):
            continue
        for token in re.split(r"[·|,;/]", line):
            candidate = token.strip(" -–—")
            if not candidate or len(candidate) > 30 or len(candidate.split()) > 3:
                continue
            if "@" in candidate or any(ch.isdigit() for ch in candidate):
                continue
            if "." in candidate or "/" in candidate or not candidate[:1].isupper():
                continue
            city = candidate
    return city


def parse_cv(text: str) -> dict:
    """Heuristic field extraction from CV plain text."""
    lines = [line for line in text.splitlines()]
    nonempty = [line.strip() for line in lines if line.strip()]
    has_sections = any(_section_of(line) for line in nonempty)

    name = ""
    for line in (nonempty[:10] if has_sections else []):
        candidate = line.strip()
        if _section_of(candidate) or candidate.lower() in {"lebenslauf", "resume", "curriculum vitae", "cv"}:
            continue
        if "@" in candidate or "http" in candidate.lower() or any(ch.isdigit() for ch in candidate):
            continue
        if candidate.startswith(("-", "*", "•")) or len(candidate) > 60:
            continue
        name = candidate
        break

    emails = list(dict.fromkeys(_EMAIL_RE.findall(text)))
    contact: dict[str, str] = {}
    if emails:
        contact["E-Mail"] = emails[0]
    phone_match = _PHONE_RE.search(text)
    if phone_match:
        contact["Telefon"] = re.sub(r"\s+", " ", phone_match.group(0)).strip()
    link_match = _LINK_RE.search(text)
    if link_match:
        contact["LinkedIn"] = link_match.group(0).rstrip(".,;")
    place_match = re.search(r"(?:^|\n)\s*(?:Ort|Stadt|City)\s*:\s*(.+)", text)
    city = place_match.group(1).strip() if place_match else ""
    if not city:
        plz = _PLZ_RE.search(text)
        if plz:
            city = plz.group(1).strip()
    if not city:
        city = _city_from_contact_lines(nonempty)
    if city:
        contact["Ort"] = city

    sections: dict[str, list[str]] = {key: [] for key in ("summary", "experience", "education", "skills",
                                                             "languages", "projects")}
    current: str | None = None
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        sec = _section_of(stripped)
        if sec:
            current = sec if sec != "contact" else None
            continue
        if current:
            sections[current].append(raw)

    summary = " ".join(_clean(line) for line in _join_wrapped(sections["summary"])).strip()

    experience: list[dict] = []
    entry: dict | None = None
    for line in _join_wrapped(sections["experience"]):
        stripped = line
        cleaned = _clean(stripped)
        if not cleaned:
            continue
        date_match = _DATE_RE.search(cleaned)
        if date_match:
            period = f"{date_match.group(1)}–{date_match.group(2)}"
            head = (cleaned[:date_match.start()] + cleaned[date_match.end():]).strip(" -–—|·•,")
            title, company = _split_title_company(head)
            entry = {"title": title, "company": company, "period": period, "bullets": []}
            experience.append(entry)
            continue
        is_bullet = stripped[:1] in _BULLET_CHARS
        if entry is None:
            entry = {"title": cleaned, "company": "", "period": "", "bullets": []}
            experience.append(entry)
            continue
        if (not is_bullet and not entry["bullets"] and not entry["company"] and len(cleaned) <= 60):
            entry["company"] = cleaned
            continue
        entry["bullets"].append(cleaned)
    if not experience and sections["experience"]:
        text_only = [_clean(line) for line in _join_wrapped(sections["experience"]) if _clean(line)]
        if text_only:
            experience.append({"title": "", "company": "", "period": "", "bullets": text_only})

    education = [_clean(line) for line in _join_wrapped(sections["education"]) if _clean(line)]
    languages = [_clean(line) for line in _join_wrapped(sections["languages"]) if _clean(line)]
    if not languages:
        known = re.findall(r"\b(Deutsch|Englisch|German|English|Französisch|French|Spanisch|Spanish|"
                           r"Italienisch|Italian|Niederländisch|Dutch|Polnisch|Polish)\b[^\n,;|]{0,30}", text)
        languages = list(dict.fromkeys(m.strip(" -–—:") for m in known))[:6]

    extra_languages: list[str] = []
    skills: list[str] = []
    for raw_line in _join_wrapped(sections["skills"]):
        stripped = raw_line.strip()
        cleaned = _clean(stripped)
        if not cleaned:
            continue
        label = ""
        body = cleaned
        if ":" in cleaned and len(cleaned.partition(":")[0].strip()) <= 30:
            label, _, body = cleaned.partition(":")
            label = label.strip()
        else:
            m = re.match(r"^(.{1,30}?)\s{2,}(\S.*)$", stripped)
            if m:
                label, body = m.group(1).strip(), m.group(2)
        if label.lower() in {"sprachen", "languages", "sprachkenntnisse"}:
            items = [item.strip(" -–—:") for item in re.split(r"[,;]", body) if item.strip()]
            extra_languages.extend(items)
            continue
        items = [item.strip(" -–—:") for item in re.split(r"[,;]", body) if item.strip()]
        if items:
            if label:
                skills.append(f"{label}: {', '.join(items)}")
            elif cleaned.lower().startswith("skills:"):
                skills.append(cleaned)
            else:
                skills.append("Skills: " + ", ".join(items))
    if extra_languages:
        bases = {item.split("(")[0].strip().lower() for item in extra_languages if item.strip()}
        languages = [item for item in languages if item.split("(")[0].strip().lower() not in bases]
        for item in extra_languages:
            if item not in languages:
                languages.append(item)
    if not skills:
        found = [skill for skill in _KNOWN_SKILLS if re.search(rf"(?<![A-Za-z0-9+#]){re.escape(skill)}(?![A-Za-z0-9+#])",
                                                                text)]
        if found:
            skills.append("Erkannt: " + ", ".join(found[:20]))

    projects: list[dict] = []
    proj: dict | None = None
    for raw in _join_wrapped(sections["projects"]):
        stripped = raw
        cleaned = _clean(stripped)
        if not cleaned:
            continue
        if stripped[:1] in _BULLET_CHARS and proj is not None:
            proj["bullets"].append(cleaned)
        else:
            proj = {"title": cleaned, "bullets": []}
            projects.append(proj)

    roles: list[str] = []
    for exp in experience:
        title = exp["title"].strip().lower()
        if not title:
            continue
        if title not in roles:
            roles.append(title)
        stripped = re.sub(r"^(senior|junior|lead|principal|staff)\s+", "", title).strip()
        if stripped and stripped not in roles:
            roles.append(stripped)
    if has_sections and len(nonempty) >= 2:
        headline = nonempty[1]
        if ("@" not in headline and "http" not in headline.lower()
                and not any(ch.isdigit() for ch in headline) and len(headline) <= 80
                and not _section_of(headline)):
            first = re.split(r"\s*[·|]\s*|\s+[–—]\s+", headline)[0].strip().lower()
            if first and len(first.split()) <= 4:
                if first in roles:
                    roles.remove(first)
                roles.insert(0, first)
    if not roles:
        target = re.search(r"(?:Zielrolle|Zielposition|Gesuchte Position|Target role)\s*:\s*(.+)", text, re.I)
        if target:
            roles = [part.strip().lower() for part in re.split(r"[,;/]", target.group(1)) if part.strip()]

    return {
        "name": name, "contact": contact, "roles": roles, "skills": skills, "city": city,
        "summary": summary, "experience": experience, "education": education,
        "languages": languages, "projects": projects,
        "remote_mentioned": bool(re.search(r"\bremote\b", text, re.I)),
    }


def cv_markdown(data: dict) -> str:
    """Render parsed CV facts into the ``profile.md`` layout the parser expects."""
    lines: list[str] = ["# Profil", "", "## Name", data.get("name") or "", "", "## Kontakt"]
    contact = data.get("contact") or {}
    for key in ("E-Mail", "Telefon", "Ort", "LinkedIn"):
        if contact.get(key):
            lines.append(f"- {key}: {contact[key]}")
    if len(lines) == 7:
        lines.append("- ")
    lines += ["", "## Rollen"]
    lines += [f"- {role}" for role in data.get("roles") or []] or ["- "]
    lines += ["", "## Skills"]
    lines += [f"- {skill}" for skill in data.get("skills") or []] or ["- "]
    lines += ["", "## Standorte"]
    lines.append(f"- {data['city']}" if data.get("city") else "- ")
    if data.get("remote_mentioned"):
        lines.append("- remote: ja")
    lines += ["", "## Ausschluss", "", "## Zusammenfassung", data.get("summary") or "", "", "## Erfahrung"]
    experience = data.get("experience") or []
    if not experience:
        lines.append("")
    for exp in experience:
        title = exp.get("title") or "Station"
        company = exp.get("company") or ""
        period = exp.get("period") or ""
        head = f"### {title}"
        if company:
            head += f" — {company}"
        if period:
            head += f" ({period})"
        lines.append(head)
        for bullet in exp.get("bullets") or []:
            lines.append(f"- {bullet}")
        lines.append("")
    lines += ["## Ausbildung"]
    lines += [f"- {item}" for item in data.get("education") or []] or ["- "]
    lines += ["", "## Sprachen"]
    lines += [f"- {item}" for item in data.get("languages") or []] or ["- "]
    lines += ["", "## Projekte"]
    projects = data.get("projects") or []
    if not projects:
        lines.append("")
    for project in projects:
        lines.append(f"### {project.get('title') or 'Projekt'}")
        for bullet in project.get("bullets") or []:
            lines.append(f"- {bullet}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _hints(data: dict) -> list[str]:
    hints: list[str] = []
    if not data.get("name"):
        hints.append("Name nicht erkannt — bitte in „## Name“ eintragen.")
    if not data.get("roles"):
        hints.append("Keine Rollen aus Stationen abgeleitet — bitte Zielrollen unter „## Rollen“ ergänzen.")
    if not data.get("skills"):
        hints.append("Skills nicht erkannt — bitte unter „## Skills“ ergänzen.")
    if not data.get("experience"):
        hints.append("Keine Berufserfahrung erkannt — Abschnitt „## Erfahrung“ prüfen.")
    if not data.get("city"):
        hints.append("Ort nicht erkannt — bitte unter „## Standorte“ ergänzen.")
    if not data.get("contact"):
        hints.append("Keine Kontaktdaten erkannt.")
    hints.append("Entwurf aus dem Lebenslauf — Angaben prüfen und ggf. ergänzen, dann speichern.")
    return hints


def safe_cv_name(filename: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(filename).name).strip(".-")
    return name[:120] or "cv"


def draft_from_text(text: str) -> dict:
    data = parse_cv(text)
    return {"draft": cv_markdown(data), "hints": _hints(data), "parsed": {
        "name": data["name"], "roles": data["roles"], "skills": data["skills"],
        "languages": data["languages"], "experience": len(data["experience"]),
        "education": len(data["education"]),
    }}


def store_and_draft(home: Path, filename: str, raw: bytes) -> dict:
    """Save the uploaded CV under ``home/cv/``, extract text and return a profile draft."""
    if len(raw) > MAX_CV_BYTES:
        raise ValueError("file too large (max 10 MB)")
    safe_name = safe_cv_name(filename)
    cv_dir = home / "cv"
    cv_dir.mkdir(parents=True, exist_ok=True)
    target = cv_dir / safe_name
    target.write_bytes(raw)
    try:
        text = extract_cv_text(target)
    except ValueError:
        target.unlink(missing_ok=True)
        raise
    (cv_dir / f"{safe_name}.txt").write_text(text, encoding="utf-8")
    result = draft_from_text(text)
    result.update({"saved": str(target), "text_path": str(cv_dir / f"{safe_name}.txt"),
                   "chars": len(text)})
    return result


def write_profile(home: Path, markdown: str) -> dict:
    """Write ``profile.md`` atomically, keeping the previous version under ``backups/``."""
    if not markdown.strip():
        raise ValueError("empty profile")
    if len(markdown) > 200_000:
        raise ValueError("profile too large")
    home.mkdir(parents=True, exist_ok=True)
    path = home / "profile.md"
    backup = ""
    if path.exists():
        backups = home / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup_path = backups / f"profile-{stamp}.md"
        backup_path.write_bytes(path.read_bytes())
        backup = str(backup_path)
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(markdown, encoding="utf-8")
    tmp.replace(path)
    return {"path": str(path), "backup": backup, "chars": len(markdown)}
