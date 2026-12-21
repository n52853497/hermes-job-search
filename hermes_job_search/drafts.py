"""Application drafts: resume + optional cover letter + e-mail in one place.

Lifecycle: ``draft`` -> (approve) -> ``approved`` -> (send) -> ``sent`` or
``failed``. Editing any field resets an approved draft to ``draft`` so the
approval always refers to the exact content that will be sent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import data_home, load_config
from .documents import generate_documents
from .mail import MailError, build_email_draft, send_draft_email, smtp_config
from .microsoft_oauth import OAuthError, ensure_access_token, oauth_status
from .profile import load_profile
from .store import Store


class DraftError(ValueError):
    """Invalid draft transition or file request."""


def create_draft(home: Path | str | None, store: Store, job_id: str, *,
                 language: str | None = None, cover_letter: bool | None = None) -> dict[str, Any]:
    """Generate resume (+ letter when asked) and the e-mail draft, stored as ``draft``."""
    home = Path(home or data_home())
    profile = load_profile(home)
    if profile is None:
        raise FileNotFoundError(f"kein Profil unter {home / 'profile.md'}")
    job = store.get_job(job_id)
    if not job:
        raise KeyError(f"unbekannte Stelle {job_id!r}")
    docs = generate_documents(home, store, job_id, profile=profile, language=language,
                              cover_letter=cover_letter)
    email = build_email_draft(job, profile, language=docs["language"],
                              cover_letter=bool(docs.get("cover_letter")))
    draft = store.upsert_draft(
        job_id, to_addr=email["to_addr"], subject=email["subject"], body=email["body"],
        language=docs["language"], cover_letter=bool(docs.get("cover_letter")),
        docs_dir=docs["folder"],
    )
    draft["docs"] = docs
    return draft


def _docs_for_draft(draft: dict[str, Any]) -> dict[str, dict[str, str]]:
    folder = Path(draft["docs_dir"])
    out: dict[str, dict[str, str]] = {
        "resume": {"pdf": str(folder / "resume.pdf"), "html": str(folder / "resume.html"),
                   "md": str(folder / "resume.md")},
    }
    if draft.get("cover_letter"):
        pdf = folder / "cover_letter.pdf"
        if pdf.exists():
            out["cover_letter"] = {"pdf": str(pdf), "html": str(folder / "cover_letter.html"),
                                   "md": str(folder / "cover_letter.md")}
    return out


def draft_file(draft: dict[str, Any], name: str) -> Path:
    """Resolve one of the allowed document files of a draft."""
    allowed = {"resume.pdf", "resume.md", "resume.html",
               "cover_letter.pdf", "cover_letter.md", "cover_letter.html"}
    if name not in allowed:
        raise DraftError("unbekannte Datei")
    if name.startswith("cover_letter") and not draft.get("cover_letter"):
        raise DraftError("dieser Entwurf hat kein Anschreiben")
    path = Path(draft["docs_dir"]) / name
    if not path.exists():
        raise DraftError("Datei nicht gefunden – Entwurf neu erzeugen")
    return path


def _mark_tracker_applied(store: Store, job_id: str, followup_days: int = 7) -> None:
    row = store.conn.execute(
        "SELECT id FROM applications WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job_id,)
    ).fetchone()
    if row:
        store.update_application(int(row["id"]), status="applied", followup_days=followup_days)
    else:
        store.create_application(job_id, status="applied", followup_days=followup_days)


def send_draft(home: Path | str | None, store: Store, draft_id: int, *,
               cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Send an approved draft. Records ``sent`` (tracker: applied) or ``failed``."""
    home = Path(home or data_home())
    draft = store.get_draft(draft_id)
    if not draft:
        raise KeyError(f"unbekannter Entwurf {draft_id}")
    if draft["status"] == "sent":
        raise DraftError("Entwurf wurde bereits gesendet")
    if draft["status"] != "approved":
        raise DraftError("Entwurf muss vor dem Senden freigegeben werden")
    status = oauth_status(home)
    use_oauth = cfg is None and bool(status.get("connected"))
    smtp = cfg if cfg is not None else smtp_config(home)
    if smtp is None:
        raise MailError("SMTP nicht eingerichtet oder smtp.json nicht privat (chmod 600)")
    try:
        if use_oauth:
            token = ensure_access_token(home)
            send_draft_email(smtp, draft["to_addr"], draft["subject"], draft["body"],
                             docs=_docs_for_draft(draft), access_token=token,
                             username=str(status.get("account") or "") or None)
        else:
            send_draft_email(smtp, draft["to_addr"], draft["subject"], draft["body"],
                             docs=_docs_for_draft(draft))
    except (MailError, OAuthError) as exc:
        store.set_draft_status(draft_id, "failed", str(exc))
        raise MailError(str(exc)) from exc
    followup_days = int((load_config(home).get("tracker") or {}).get("followup_days", 7))
    _mark_tracker_applied(store, draft["job_id"], followup_days)
    return store.set_draft_status(draft_id, "sent")


def approve_draft(home: Path | str | None, store: Store, draft_id: int, *,
                  auto_send: bool | None = None, cfg: dict[str, Any] | None = None
                  ) -> dict[str, Any]:
    """Approve a draft; with ``auto_send`` (or config setting) send right after."""
    home = Path(home or data_home())
    draft = store.get_draft(draft_id)
    if not draft:
        raise KeyError(f"unbekannter Entwurf {draft_id}")
    if draft["status"] == "sent":
        raise DraftError("Entwurf wurde bereits gesendet")
    if auto_send is None:
        auto_send = bool((load_config(home).get("drafts") or {}).get("auto_send_after_approve"))
    approved = store.set_draft_status(draft_id, "approved")
    if not auto_send:
        return approved
    if smtp_config(home) is None and cfg is None:
        approved["send_error"] = "SMTP nicht eingerichtet – Freigabe gespeichert, Versand ausstehend"
        return approved
    try:
        return send_draft(home, store, draft_id, cfg=cfg)
    except MailError as exc:
        failed = store.get_draft(draft_id) or approved
        failed["send_error"] = str(exc)
        return failed
