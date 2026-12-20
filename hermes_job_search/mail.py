"""Application e-mail drafts and SMTP sending.

The email always goes to whoever the posting names (first address found in the
description), never invented. Sending is gated by an explicit approve step and
needs a local ``smtp.json`` in the data home (mode 600); credentials never leave
that file, never appear in errors or in the repository.
"""

from __future__ import annotations

import json
import re
import smtplib
import stat
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from .config import data_home
from .profile import Profile

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BAD_EMAIL_BITS = ("example.", "@example", "noreply", "no-reply", "donotsend", "sentry")


class MailError(RuntimeError):
    """SMTP problem with a message safe to show (no credentials)."""


def recipient_from_job(job: dict[str, Any]) -> str:
    """First usable e-mail address mentioned in the posting, else ''."""
    text = " ".join(str(job.get(k) or "") for k in ("contact_email", "description", "title"))
    for match in _EMAIL_RE.finditer(text):
        address = match.group(0).strip(".,;:()<>").lower()
        if any(bit in address for bit in _BAD_EMAIL_BITS):
            continue
        return address
    return ""


def _docs_sentence(language: str, cover_letter: bool) -> str:
    if language == "en":
        return ("Attached you will find my resume as a PDF"
                + (" and my cover letter." if cover_letter else "."))
    return ("Meinen Lebenslauf finden Sie als PDF im Anhang"
            + (" sowie mein Anschreiben." if cover_letter else "."))


def build_email_draft(job: dict[str, Any], profile: Profile, *, language: str = "de",
                      cover_letter: bool = False, contact_email: str | None = None) -> dict[str, str]:
    """Short, factual application e-mail built only from profile + posting fields."""
    lang = "en" if str(language).lower().startswith("en") else "de"
    title = str(job.get("title") or "").strip()
    company = str(job.get("company") or "").strip()
    role = title or ("die ausgeschriebene Stelle" if lang == "de" else "the advertised role")
    to_addr = contact_email if contact_email is not None else recipient_from_job(job)

    if lang == "en":
        subject = f"Application: {title}" + (f" – {profile.name}" if profile.name else "")
        greeting = "Dear Sir or Madam,"
        opening = f"I would like to apply for the position as {role}" + (f" at {company}." if company else ".")
        closing = "Kind regards,"
        attachments = ("Attachments: resume (PDF)" + (", cover letter (PDF)" if cover_letter else ""))
    else:
        subject = f"Bewerbung als {role}" + (f" – {profile.name}" if profile.name else "")
        greeting = "Sehr geehrte Damen und Herren,"
        opening = f"hiermit bewerbe ich mich um die Stelle als {role}" + (f" bei {company}." if company else ".")
        closing = "Mit freundlichen Grüßen,"
        attachments = ("Anlagen: Lebenslauf (PDF)" + (", Anschreiben (PDF)" if cover_letter else ""))

    lines: list[str] = [greeting, "", opening]
    if profile.summary:
        lines += ["", " ".join(profile.summary.split())]
    lines += ["", _docs_sentence(lang, cover_letter)]
    if profile.contact.get("phone"):
        lines += ["", ("You can reach me at " if lang == "en" else "Sie erreichen mich unter ")
                  + profile.contact["phone"] + "."]
    lines += ["", closing, profile.name or "", attachments]
    body = "\n".join(lines).strip() + "\n"
    return {"to_addr": to_addr, "subject": subject, "body": body, "language": lang}


def smtp_config(home: Path | str | None = None) -> dict[str, Any] | None:
    """Load ``smtp.json`` when present and private (0600); else None."""
    path = Path(home or data_home()) / "smtp.json"
    if not path.exists():
        return None
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        return None
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    if not isinstance(cfg, dict) or not cfg.get("host") or not cfg.get("from"):
        return None
    return cfg


def smtp_status(home: Path | str | None = None) -> dict[str, Any]:
    """Whether sending is configured, without disclosing any credential."""
    home = Path(home or data_home())
    path = home / "smtp.json"
    if not path.exists():
        return {"configured": False,
                "detail": f"SMTP nicht eingerichtet: {path} fehlt (host, port, username, "
                          "password, from; Rechte 600)."}
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        return {"configured": False,
                "detail": f"{path} ist für andere lesbar (Rechte {mode:o}) – bitte chmod 600."}
    if smtp_config(home) is None:
        return {"configured": False, "detail": f"{path} unvollständig (host und from nötig)."}
    return {"configured": True, "detail": "SMTP eingerichtet."}


def _pdf_attachments(docs: dict[str, Any] | None) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    if not docs:
        return out
    for key, filename in (("resume", "Lebenslauf.pdf"), ("cover_letter", "Anschreiben.pdf")):
        entry = docs.get(key)
        if isinstance(entry, dict) and entry.get("pdf"):
            path = Path(entry["pdf"])
            if path.exists():
                out.append((filename, path))
    return out


def send_draft_email(cfg: dict[str, Any], to_addr: str, subject: str, body: str,
                     docs: dict[str, Any] | None = None) -> None:
    """Send one application e-mail with the PDFs attached via ``cfg`` (smtp.json)."""
    to_addr = (to_addr or "").strip()
    if not _EMAIL_RE.fullmatch(to_addr):
        raise MailError(f"ungültige Empfängeradresse: {to_addr!r}")
    if not (subject or "").strip():
        raise MailError("Betreff fehlt")
    message = EmailMessage()
    message["From"] = str(cfg.get("from") or "")
    message["To"] = to_addr
    message["Subject"] = subject.strip()
    message.set_content(body or "")
    for filename, path in _pdf_attachments(docs):
        message.add_attachment(path.read_bytes(), maintype="application", subtype="pdf",
                               filename=filename)
    host = str(cfg.get("host") or "")
    port = int(cfg.get("port") or 587)
    try:
        if bool(cfg.get("ssl")) or port == 465:
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=30)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
            if bool(cfg.get("starttls", True)):
                server.starttls()
        with server:
            if cfg.get("username"):
                server.login(str(cfg["username"]), str(cfg.get("password") or ""))
            server.send_message(message)
    except smtplib.SMTPException as exc:
        raise MailError(f"SMTP-Fehler: {type(exc).__name__}: {exc}") from exc
    except OSError as exc:
        raise MailError(f"SMTP-Verbindung fehlgeschlagen: {type(exc).__name__}") from exc
