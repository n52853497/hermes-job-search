"""Tailored resume and cover letter from the profile — facts only.

Every sentence comes from ``profile.md``: bullets are *selected* by overlap with
the posting, never rewritten into new claims. Output: Markdown, self-contained
HTML (single column, ATS-friendly) and a minimal text PDF written with plain
Python (no browser, no external library).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

from .config import data_home, documents_dir
from .profile import Profile, load_profile

_STOPWORDS = {
    "und", "oder", "der", "die", "das", "mit", "für", "von", "im", "in", "zu", "den", "dem",
    "ein", "eine", "einen", "einem", "als", "auf", "aus", "bei", "ist", "sind", "wird", "werden",
    "the", "and", "for", "with", "you", "your", "are", "our", "that", "this", "from", "will",
    "have", "has", "not", "but", "all", "can", "more", "into", "their", "they", "they're",
}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-zA-ZäöüÄÖÜß0-9+#.]{4,}", (text or "").lower())
    return {w.strip(".") for w in words if w not in _STOPWORDS}


def select_bullets(profile: Profile, job_text: str, max_bullets: int = 5) -> list[tuple[str, str]]:
    """Pick the profile bullets with the most word overlap with the posting."""
    wanted = _tokens(job_text)
    scored: list[tuple[int, int, tuple[str, str]]] = []
    for index, item in enumerate(profile.experience_bullets()):
        ctx, bullet = item
        score = len(wanted & _tokens(f"{ctx} {bullet}"))
        scored.append((score, index, item))
    chosen = [entry for entry in sorted(scored, key=lambda e: (-e[0], e[1])) if entry[0] > 0][:max_bullets]
    if not chosen:
        chosen = scored[: min(2, len(scored))]
    chosen.sort(key=lambda e: e[1])
    return [entry[2] for entry in chosen]


def _contact_line(profile: Profile) -> str:
    return " · ".join(v for v in profile.contact.values() if v)


def _ordered_skill_groups(profile: Profile, job_text: str) -> list[tuple[str, list[str]]]:
    lower = (job_text or "").lower()

    def hit(skill: str) -> bool:
        return skill.lower() in lower

    groups: list[tuple[str, list[str]]] = []
    if profile.skill_groups:
        for label, items in profile.skill_groups:
            ordered = sorted(items, key=lambda s: (not hit(s), items.index(s)))
            groups.append((label, ordered))
    elif profile.skills:
        groups.append(("", sorted(profile.skills, key=lambda s: not hit(s))))
    return groups


LANGUAGES = ("de", "en")

_LABELS: dict[str, dict[str, str]] = {
    "de": {
        "resume_default": "Lebenslauf",
        "target": "Zielrolle",
        "profile": "Profil",
        "skills": "Kenntnisse",
        "experience": "Berufserfahrung",
        "education": "Ausbildung",
        "languages": "Sprachen",
        "projects": "Projekte",
        "role_default": "die ausgeschriebene Stelle",
        "company_default": "Ihr Unternehmen",
        "subject": "Betreff: Bewerbung als {title}",
        "salutation": "Sehr geehrte Damen und Herren,",
        "opening": "die Stelle als {title} bei {company} passt zu meinem Profil. ",
        "focus": "Die Schwerpunkte des Profils decken sich mit der Ausschreibung: {focus}. ",
        "cv_note": "Im beigefügten Lebenslauf finden Sie die Stationen und Aufgaben im Detail.",
        "bullets_intro": "Aus meiner bisherigen Arbeit nenne ich zwei Punkte, die für diese Rolle zählen:",
        "closing_sentence": "Über ein Gespräch freue ich mich.",
        "signoff": "Mit freundlichen Grüßen",
    },
    "en": {
        "resume_default": "Resume",
        "target": "Target role",
        "profile": "Profile",
        "skills": "Skills",
        "experience": "Experience",
        "education": "Education",
        "languages": "Languages",
        "projects": "Projects",
        "role_default": "the advertised role",
        "company_default": "your company",
        "subject": "Subject: Application for {title}",
        "salutation": "Dear Hiring Manager,",
        "opening": "the {title} role at {company} matches my profile. ",
        "focus": "My profile covers the areas your posting asks for: {focus}. ",
        "cv_note": "The attached resume lists my roles and responsibilities in detail.",
        "bullets_intro": "Two points from my previous work that are relevant to this role:",
        "closing_sentence": "I would welcome the opportunity to talk.",
        "signoff": "Kind regards",
    },
}


def normalize_language(value: str | None) -> str:
    """Return a supported document language; anything unknown falls back to ``de``."""
    lang = (value or "de").strip().lower()[:2]
    return lang if lang in LANGUAGES else "de"


def render_resume_markdown(job: dict[str, Any], profile: Profile, language: str = "de") -> str:
    lang = normalize_language(language)
    L = _LABELS[lang]
    title = str(job.get("title") or "").strip()
    company = str(job.get("company") or "").strip()
    job_text = f"{title}\n{job.get('description') or ''}"

    lines: list[str] = [f"# {profile.name or L['resume_default']}", ""]
    contact = _contact_line(profile)
    if contact:
        lines += [contact, ""]
    if title or company:
        target = " — ".join(part for part in (title, company) if part)
        lines += [f"**{L['target']}:** {target}", ""]
    if profile.summary:
        lines += [f"## {L['profile']}", "", profile.summary, ""]

    groups = _ordered_skill_groups(profile, job_text)
    if groups:
        lines += [f"## {L['skills']}", ""]
        for label, items in groups:
            if not items:
                continue
            prefix = f"**{label}:** " if label else ""
            lines.append(f"- {prefix}{', '.join(items)}")
        lines.append("")

    selected = select_bullets(profile, job_text)
    if profile.experience:
        lines += [f"## {L['experience']}", ""]
        by_ctx: dict[str, list[str]] = {}
        for ctx, bullet in selected:
            by_ctx.setdefault(ctx, []).append(bullet)
        for exp in profile.experience:
            ctx = " @ ".join(part for part in (exp.title, exp.company) if part)
            header = " — ".join(part for part in (exp.title, exp.company) if part)
            if exp.period:
                header = f"{header} ({exp.period})"
            lines += [f"### {header}", ""]
            bullets = by_ctx.get(ctx) or exp.bullets[:2]
            for bullet in bullets:
                lines.append(f"- {bullet}")
            lines.append("")

    if profile.education:
        lines += [f"## {L['education']}", ""] + [f"- {item}" for item in profile.education] + [""]
    if profile.languages:
        lines += [f"## {L['languages']}", ""] + [f"- {item}" for item in profile.languages] + [""]
    if profile.projects:
        lines += [f"## {L['projects']}", ""] + [f"- {item}" for item in profile.projects] + [""]
    return "\n".join(lines).rstrip() + "\n"


def render_cover_letter_markdown(job: dict[str, Any], profile: Profile, today: date | None = None,
                                 language: str = "de") -> str:
    L = _LABELS[normalize_language(language)]
    title = str(job.get("title") or "").strip() or L["role_default"]
    company = str(job.get("company") or "").strip() or L["company_default"]
    location = str(job.get("location") or "").strip()
    job_text = f"{title}\n{job.get('description') or ''}"
    day = today or date.today()

    matched_skills = [s for s in profile.skills if s.lower() in job_text.lower()]
    focus = ", ".join(matched_skills[:5]) if matched_skills else ", ".join(profile.skills[:5])
    bullets = select_bullets(profile, job_text, max_bullets=2)

    lines: list[str] = [profile.name or "", _contact_line(profile), "", company, location, "",
                        day.strftime("%d.%m.%Y"), "", f"**{L['subject'].format(title=title)}**", "",
                        L["salutation"], ""]

    paragraph = (
        L["opening"].format(title=title, company=company)
        + (L["focus"].format(focus=focus) if focus else "")
        + L["cv_note"]
    )
    lines += [paragraph, ""]

    if bullets:
        lines += [L["bullets_intro"], ""]
        for ctx, bullet in bullets:
            where = f" ({ctx})" if ctx else ""
            lines += [f"- {bullet}{where}"]
        lines += [""]

    if profile.summary:
        lines += [profile.summary.replace("\n", " "), ""]

    lines += [L["closing_sentence"], "", L["signoff"], "", profile.name or ""]
    return "\n".join(lines).rstrip() + "\n"


def _inline(text: str) -> str:
    escaped = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)


def markdown_to_html(title: str, markdown: str, language: str = "de") -> str:
    body: list[str] = []
    in_list = False
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if line.startswith("- "):
            if not in_list:
                body.append("<ul>")
                in_list = True
            body.append(f"<li>{_inline(line[2:])}</li>")
            continue
        if in_list:
            body.append("</ul>")
            in_list = False
        if line.startswith("### "):
            body.append(f"<h3>{_inline(line[4:])}</h3>")
        elif line.startswith("## "):
            body.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("# "):
            body.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.strip():
            body.append(f"<p>{_inline(line)}</p>")
    if in_list:
        body.append("</ul>")
    css = (
        "body{font-family:Helvetica,Arial,sans-serif;font-size:11pt;line-height:1.42;"
        "color:#111;max-width:18cm;margin:2cm auto;padding:0 1cm}"
        "h1{font-size:20pt;margin:0 0 4pt}h2{font-size:13pt;margin:16pt 0 4pt;"
        "border-bottom:1px solid #999;padding-bottom:2pt}h3{font-size:11.5pt;margin:12pt 0 3pt}"
        "p{margin:0 0 6pt}ul{margin:0 0 8pt 18pt;padding:0}li{margin:0 0 3pt}"
        "@media print{body{margin:1.5cm;max-width:none}}"
    )
    return (
        f"<!doctype html>\n<html lang=\"{normalize_language(language)}\"><head><meta charset=\"utf-8\">"
        f"<title>{_inline(title)}</title><style>{css}</style></head><body>\n"
        + "\n".join(body)
        + "\n</body></html>\n"
    )


def markdown_to_lines(markdown: str) -> list[tuple[str, bool]]:
    """Flatten Markdown into ``(text, bold)`` lines for the PDF writer."""
    out: list[tuple[str, bool]] = []
    for raw in markdown.splitlines():
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", raw.strip())
        if not line:
            out.append(("", False))
        elif line.startswith("### "):
            out.append((line[4:], True))
        elif line.startswith("## "):
            out.append((line[3:].upper(), True))
        elif line.startswith("# "):
            out.append((line[2:], True))
        elif line.startswith("- "):
            out.append(("- " + line[2:], False))
        else:
            out.append((line, False))
    return out


def _wrap(text: str, width: int = 92) -> list[str]:
    if len(text) <= width:
        return [text]
    words = text.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _pdf_escape(text: str) -> str:
    text = (text.replace("–", "-").replace("—", "-").replace("…", "...")
            .replace("„", '"').replace("“", '"').replace("”", '"')
            .replace("‚", "'").replace("‘", "'").replace("’", "'"))
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def minimal_pdf(lines: Iterable[tuple[str, bool]]) -> bytes:
    """Single-column text PDF (A4, Helvetica 10.5pt) — enough for an ATS text layer."""
    wrapped: list[tuple[str, bool]] = []
    for text, bold in lines:
        for part in _wrap(text):
            wrapped.append((part, bold))
    if not wrapped:
        wrapped = [("", False)]

    page_height, top, bottom, step, left = 841.89, 790.0, 55.0, 14.5, 50.0
    per_page = max(1, int((top - bottom) // step))
    pages = [wrapped[i:i + per_page] for i in range(0, len(wrapped), per_page)]

    objects: list[bytes] = []
    # 1 catalog, 2 pages, 3 font regular, 4 font bold
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"")  # pages placeholder
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

    page_ids: list[int] = []
    for page in pages:
        content = ["BT"]
        y = top
        for text, bold in page:
            font = "/F2" if bold else "/F1"
            content.append(f"{font} 10.5 Tf 1 0 0 1 {left:.1f} {y:.1f} Tm ({_pdf_escape(text)}) Tj")
            y -= step
        content.append("ET")
        stream = "\n".join(content).encode("latin-1")
        content_obj = b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        objects.append(content_obj)
        content_id = len(objects)
        page_obj = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 {page_height}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        objects.append(page_obj)
        page_ids.append(len(objects))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
    ).encode("ascii")
    return bytes(out)


_COVER_LETTER_RE = re.compile(
    r"anschreiben|bewerbungsschreiben|motivationsschreiben|cover[\s-]?letter|letter of motivation",
    re.I,
)


_NO_COVER_LETTER_RE = re.compile(
    r"(?:kein(?:e|en)?|ohne)\s+(?:[\w-]+\s+){0,2}anschreiben"
    r"|anschreiben[^.\n]{0,40}(?:nicht\s+(?:nötig|erforderlich|notwendig|gewünscht)|entfällt|optional)"
    r"|no cover letter|without (?:a )?cover letter|cover letter[^.\n]{0,20}(?:optional|not required)",
    re.I,
)


def cover_letter_requested(job: dict[str, Any]) -> bool:
    """True when the posting itself asks for a cover letter (negations excluded)."""
    text = " ".join(str(job.get(k) or "") for k in ("title", "description"))
    if _NO_COVER_LETTER_RE.search(text):
        return False
    return bool(_COVER_LETTER_RE.search(text))


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:40] or "job"


def generate_documents(home: Path | str | None, store: Any, job_id: str,
                       profile: Profile | None = None, language: str | None = None,
                       cover_letter: bool | None = None) -> dict[str, Any]:
    """Write resume (always) and cover letter (only when the posting asks for it).

    ``cover_letter=None`` means auto: check the posting wording; ``True`` forces
    the letter, ``False`` skips it.
    """
    home = Path(home) if home else data_home()
    job = store.get_job(job_id)
    if not job:
        raise KeyError(f"unbekannte Stelle {job_id!r}")
    profile = profile or load_profile(home)
    if profile is None:
        raise FileNotFoundError(f"kein Profil unter {home / 'profile.md'}")
    if language is None:
        from .config import load_config
        cfg = load_config(home)
        language = (cfg.get("documents") or {}).get("language") or "de"
    lang = normalize_language(language)

    folder = documents_dir(home) / f"{_slug(job.get('company', ''))}-{_slug(job.get('title', ''))}-{job_id[:8]}" / lang
    folder.mkdir(parents=True, exist_ok=True)

    requested = cover_letter_requested(job)
    want_letter = requested if cover_letter is None else bool(cover_letter)
    resume_md = render_resume_markdown(job, profile, language=lang)
    files: list[tuple[str, str]] = [("resume", resume_md)]
    if want_letter:
        files.append(("cover_letter", render_cover_letter_markdown(job, profile, language=lang)))
    paths: dict[str, Any] = {}
    for name, md in files:
        md_path = folder / f"{name}.md"
        html_path = folder / f"{name}.html"
        pdf_path = folder / f"{name}.pdf"
        md_path.write_text(md, encoding="utf-8")
        html_path.write_text(markdown_to_html(f"{name} — {job.get('title', '')}", md, language=lang),
                             encoding="utf-8")
        pdf_path.write_bytes(minimal_pdf(markdown_to_lines(md)))
        paths[name] = {"md": str(md_path), "html": str(html_path), "pdf": str(pdf_path)}
    return {"folder": str(folder), "language": lang, "resume": paths["resume"],
            "cover_letter_requested": requested, "cover_letter": paths.get("cover_letter")}
