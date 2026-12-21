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
import time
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


def _xoauth2_string(username: str, access_token: str) -> str:
    """SASL XOAUTH2 initial response for SMTP AUTH (never log this value)."""
    return f"user={username}\x01auth=Bearer {access_token}\x01\x01"


def send_draft_email(cfg: dict[str, Any], to_addr: str, subject: str, body: str,
                     docs: dict[str, Any] | None = None, *,
                     access_token: str | None = None, username: str | None = None) -> None:
    """Send one application e-mail with the PDFs attached via ``cfg`` (smtp.json).

    With ``access_token`` the SMTP login uses SASL XOAUTH2 (Microsoft Entra)
    instead of a stored password; ``username`` then defaults to the configured
    SMTP username.
    """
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
            if access_token:
                xoauth_user = str(username or cfg.get("username") or cfg.get("from") or "")
                auth_value = _xoauth2_string(xoauth_user, str(access_token))
                server.auth("XOAUTH2", lambda challenge=None: auth_value if challenge is None else "")
            elif cfg.get("username"):
                server.login(str(cfg["username"]), str(cfg.get("password") or ""))
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError(_smtp_auth_error_message(exc)) from exc
    except smtplib.SMTPException as exc:
        raise MailError(f"SMTP-Fehler: {type(exc).__name__}: {exc}") from exc
    except OSError as exc:
        raise MailError(f"SMTP-Verbindung fehlgeschlagen: {type(exc).__name__}") from exc


def _smtp_auth_error_message(exc: smtplib.SMTPAuthenticationError) -> str:
    """Explain a rejected login without echoing any credentials."""
    raw = exc.smtp_error
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    text = str(raw or "")
    low = text.lower()
    if "basic authentication is disabled" in low or "5.7.139" in low:
        if "smtpclientauthentication is disabled" in low:
            return (
                "SMTP-Anmeldung abgelehnt: Für dieses Postfach ist SMTP AUTH "
                "serverseitig deaktiviert (535 5.7.139, SmtpClientAuthentication is disabled "
                "for the Mailbox). Bei Outlook.com/Hotmail gibt es dafür keinen Nutzerschalter; "
                "bitte einen anderen SMTP-Anbieter (mit App-Passwort) verwenden."
            )
        return (
            "SMTP-Anmeldung mit Passwort abgelehnt: Der Server erlaubt kein Passwort-Login "
            "(Basic Authentication deaktiviert, 535 5.7.139). Outlook.com/Hotmail verlangt "
            "OAuth2 (XOAUTH2); ein App-Passwort hilft dort nicht. Bitte das Microsoft-OAuth-"
            "Konto im Entwürfe-Tab verbinden – falls es verbunden ist, lehnt das Postfach "
            "SMTP AUTH ab; dann einen anderen SMTP-Anbieter mit App-Passwort verwenden."
        )
    detail = " ".join(text.split())[:180]
    if detail:
        return f"SMTP-Anmeldung fehlgeschlagen – Benutzername/Passwort prüfen ({detail})."
    return "SMTP-Anmeldung fehlgeschlagen – Benutzername/Passwort prüfen."


# -- SMTP account settings (write-only from the dashboard) ------------------

def _smtp_file(home: Path | str | None = None) -> Path:
    return Path(home or data_home()) / "smtp.json"


def _read_smtp_raw(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def smtp_settings(home: Path | str | None = None) -> dict[str, Any]:
    """Status plus non-secret SMTP fields; the password is only reported as set/not set."""
    home = Path(home or data_home())
    status = smtp_status(home)
    out: dict[str, Any] = {
        "configured": bool(status.get("configured")),
        "detail": status.get("detail") or "",
        "host": "", "port": 587, "username": "", "from_addr": "",
        "starttls": True, "ssl": False, "password_set": False,
    }
    path = _smtp_file(home)
    if not path.exists():
        return out
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        return out  # insecure file: do not read fields back
    raw = _read_smtp_raw(path)
    if raw:
        try:
            port = int(raw.get("port") or 587)
        except (TypeError, ValueError):
            port = 587
        out.update(
            host=str(raw.get("host") or ""),
            port=port,
            username=str(raw.get("username") or ""),
            from_addr=str(raw.get("from") or ""),
            starttls=bool(raw.get("starttls", True)),
            ssl=bool(raw.get("ssl")),
            password_set=bool(str(raw.get("password") or "")),
        )
    return out


def save_smtp_config(home: Path | str | None, *, host: str, port: int = 587,
                     username: str = "", password: str | None = None,
                     from_addr: str, starttls: bool = True, ssl: bool = False) -> dict[str, Any]:
    """Write smtp.json (0600, backup of the old file); blank password keeps the old one."""
    home = Path(home or data_home())
    host = str(host or "").strip()
    if not host or any(ch.isspace() for ch in host) or "://" in host or len(host) > 253:
        raise ValueError("SMTP-Host fehlt oder ist ungültig (nur Hostname, z. B. smtp.gmail.com)")
    try:
        port = int(port)
    except (TypeError, ValueError) as exc:
        raise ValueError("Port muss eine Zahl sein") from exc
    if not 1 <= port <= 65535:
        raise ValueError("Port muss zwischen 1 und 65535 liegen")
    from_addr = str(from_addr or "").strip().lower()
    if not _EMAIL_RE.fullmatch(from_addr):
        raise ValueError("Absenderadresse ist keine gültige E-Mail-Adresse")
    username = str(username or "").strip()
    if len(username) > 320:
        raise ValueError("Benutzername ist zu lang")
    path = _smtp_file(home)
    existing = _read_smtp_raw(path)
    if password is None or password == "":
        password = str(existing.get("password") or "")
    elif len(str(password)) > 500:
        raise ValueError("Passwort ist zu lang")
    payload = {
        "host": host, "port": port, "username": username,
        "password": str(password or ""), "from": from_addr,
        "starttls": bool(starttls), "ssl": bool(ssl),
    }
    home.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backups = home / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        bak = backups / f"smtp-{stamp}.json"
        counter = 1
        while bak.exists():
            bak = backups / f"smtp-{stamp}-{counter}.json"
            counter += 1
        bak.write_bytes(path.read_bytes())
        bak.chmod(0o600)
    tmp = path.with_name(".smtp.json.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(path)
    path.chmod(0o600)
    return smtp_settings(home)


def test_smtp_connection(home: Path | str | None = None, *,
                         access_token: str | None = None,
                         username: str | None = None) -> dict[str, Any]:
    """Connect and log in without sending a message; safe messages only."""
    cfg = smtp_config(home)
    if cfg is None:
        raise MailError("SMTP nicht eingerichtet (smtp.json fehlt, Rechte nicht 600 oder host/from leer)")
    host = str(cfg.get("host") or "")
    port = int(cfg.get("port") or 587)
    try:
        if bool(cfg.get("ssl")) or port == 465:
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=15)
        else:
            server = smtplib.SMTP(host, port, timeout=15)
            if bool(cfg.get("starttls", True)):
                server.starttls()
        with server:
            if access_token:
                xoauth_user = str(username or cfg.get("username") or cfg.get("from") or "")
                auth_value = _xoauth2_string(xoauth_user, str(access_token))
                server.auth("XOAUTH2", lambda challenge=None: auth_value if challenge is None else "")
            elif cfg.get("username"):
                server.login(str(cfg["username"]), str(cfg.get("password") or ""))
            server.noop()
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError(_smtp_auth_error_message(exc)) from exc
    except smtplib.SMTPException as exc:
        raise MailError(f"SMTP-Test fehlgeschlagen: {type(exc).__name__}: {exc}") from exc
    except OSError as exc:
        raise MailError(f"SMTP-Verbindung fehlgeschlagen: {type(exc).__name__}: {exc}") from exc
    detail = ("SMTP-Verbindung und Microsoft-OAuth-Anmeldung erfolgreich." if access_token
              else "SMTP-Verbindung und Anmeldung erfolgreich.")
    return {"ok": True, "detail": detail}
