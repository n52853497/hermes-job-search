"""Dashboard backend for hermes-job-search, mounted at /api/plugins/hermes-job-search/.

Read-only endpoints plus explicit actions (scan, track, profile edit, CV import).
Everything works on the local data home only; no request leaves this host except the
scan's own public job-source calls.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from fastapi import APIRouter, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from hermes_job_search.config import (  # noqa: E402
    data_home,
    db_path,
    load_config,
    profile_path,
    read_raw_config,
    set_exclude_agencies,
    set_source_credentials,
    set_source_enabled,
    source_credentials,
    write_raw_config,
)
from hermes_job_search.cv_import import store_and_draft, write_profile  # noqa: E402
from hermes_job_search.documents import cover_letter_requested, generate_documents  # noqa: E402
from hermes_job_search.drafts import (  # noqa: E402
    DraftError,
    approve_draft,
    create_draft,
    draft_file,
    send_draft,
)
from hermes_job_search.mail import (  # noqa: E402
    MailError,
    save_smtp_config,
    smtp_settings,
    test_smtp_connection,
)
from hermes_job_search.microsoft_oauth import (  # noqa: E402
    OAuthError,
    disconnect_microsoft,
    ensure_access_token,
    oauth_status,
    poll_device_login,
    save_oauth_config,
    start_device_login,
)
from hermes_job_search.profile import Profile, load_profile, parse_profile  # noqa: E402
from hermes_job_search.scan import run_scan  # noqa: E402
from hermes_job_search.sources import AGGREGATOR_SOURCES, BOARD_SOURCES  # noqa: E402
from hermes_job_search.store import STATUSES, Store  # noqa: E402
from hermes_job_search.suggestions import add_skills, missing_suggestions  # noqa: E402

router = APIRouter()


def _store() -> Store:
    return Store(db_path(data_home()))


@router.get("/overview")
def overview() -> dict[str, Any]:
    home = data_home()
    profile = load_profile(home)
    config = load_config(home)
    with _store() as store:
        stats = store.stats()
        followups = store.due_followups()
        applications = store.list_applications(limit=100)
    sources = config.get("sources") or {}
    ba = sources.get("arbeitsagentur") or {}
    return {
        "stats": stats,
        "profile": {"present": profile is not None, "name": profile.name if profile else "",
                    "path": str(profile_path(home))},
        "sources": {
            **{name: list(sources.get(name) or []) for name in BOARD_SOURCES},
            **{name: {"enabled": bool((sources.get(name) or {}).get("enabled"))}
               for name in AGGREGATOR_SOURCES},
            "arbeitsagentur": {"enabled": bool(ba.get("enabled")), "wo": ba.get("wo") or "",
                               "was": list(ba.get("was") or [])},
        },
        "followups": followups,
        "applications": applications,
        "statuses": STATUSES,
        "home": str(home),
    }


@router.get("/jobs")
def jobs(min_score: float | None = None, verdict: str | None = None,
         unscored: bool = False, q: str | None = None, limit: int = 100) -> dict[str, Any]:
    exclude = bool((load_config(data_home()).get("scan") or {}).get("exclude_agencies"))
    with _store() as store:
        rows = store.list_jobs(min_score=min_score, verdict=verdict, unscored=unscored,
                               query=q, limit=limit, exclude_agencies=exclude)
    return {"jobs": rows, "count": len(rows), "exclude_agencies": exclude}


class AgencyFilter(BaseModel):
    enabled: bool


@router.get("/filters")
def filters() -> dict[str, Any]:
    cfg = load_config(data_home())
    return {"exclude_agencies": bool((cfg.get("scan") or {}).get("exclude_agencies"))}


@router.post("/filters/agencies")
def set_agency_filter(req: AgencyFilter) -> dict[str, Any]:
    return {"exclude_agencies": set_exclude_agencies(data_home(), req.enabled)}


class SmtpSettingsIn(BaseModel):
    host: str
    port: int = 587
    username: str = ""
    password: str | None = None
    from_addr: str
    starttls: bool = True
    ssl: bool = False


@router.get("/smtp")
def smtp_get() -> dict[str, Any]:
    return smtp_settings(data_home())


@router.post("/smtp")
def smtp_save(req: SmtpSettingsIn) -> dict[str, Any]:
    try:
        return save_smtp_config(
            data_home(), host=req.host, port=req.port, username=req.username,
            password=req.password, from_addr=req.from_addr,
            starttls=req.starttls, ssl=req.ssl,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/smtp/test")
def smtp_test() -> dict[str, Any]:
    home = data_home()
    status = oauth_status(home)
    try:
        if status.get("connected"):
            token = ensure_access_token(home)
            return test_smtp_connection(home, access_token=token,
                                        username=str(status.get("account") or "") or None)
        return test_smtp_connection(home)
    except (MailError, OAuthError) as exc:
        raise HTTPException(400, str(exc)) from exc


class MicrosoftOAuthConfigIn(BaseModel):
    client_id: str
    tenant: str = "consumers"


class MicrosoftOAuthDeviceIn(BaseModel):
    client_id: str | None = None
    tenant: str | None = None


@router.get("/oauth/microsoft/status")
def microsoft_oauth_status() -> dict[str, Any]:
    return oauth_status(data_home())


@router.post("/oauth/microsoft/config")
def microsoft_oauth_config(req: MicrosoftOAuthConfigIn) -> dict[str, Any]:
    try:
        return save_oauth_config(data_home(), client_id=req.client_id, tenant=req.tenant)
    except OAuthError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/oauth/microsoft/device")
def microsoft_oauth_device(req: MicrosoftOAuthDeviceIn | None = None) -> dict[str, Any]:
    req = req or MicrosoftOAuthDeviceIn()
    home = data_home()
    status = oauth_status(home)
    client_id = (req.client_id or "").strip() or str(status.get("client_id") or "")
    if not client_id:
        raise HTTPException(400, "Client-ID fehlt – zuerst die Entra-App-Client-ID eintragen.")
    tenant = (req.tenant or "").strip() or str(status.get("tenant") or "consumers")
    try:
        return start_device_login(home, client_id=client_id, tenant=tenant)
    except OAuthError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/oauth/microsoft/poll")
def microsoft_oauth_poll() -> dict[str, Any]:
    try:
        return poll_device_login(data_home())
    except OAuthError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/oauth/microsoft/disconnect")
def microsoft_oauth_disconnect() -> dict[str, Any]:
    try:
        return disconnect_microsoft(data_home())
    except OAuthError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/job/{job_id}")
def job(job_id: str) -> dict[str, Any]:
    with _store() as store:
        row = store.get_job(job_id)
    if not row:
        raise HTTPException(404, "job not found")
    row["description"] = (row.get("description") or "")[:6000]
    row["cover_letter_requested"] = cover_letter_requested(row)
    return row


class DocumentsRequest(BaseModel):
    language: str | None = None
    cover_letter: bool | None = None


@router.post("/job/{job_id}/documents")
def job_documents(job_id: str, req: DocumentsRequest | None = None) -> dict[str, Any]:
    req = req or DocumentsRequest()
    home = data_home()
    if load_profile(home) is None:
        raise HTTPException(400, "no profile.md")
    try:
        with _store() as store:
            result = generate_documents(home, store, job_id, language=req.language,
                                        cover_letter=req.cover_letter)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    return result


@router.post("/scan")
def scan(source: str | None = None) -> dict[str, Any]:
    if load_profile(data_home()) is None:
        raise HTTPException(400, "no profile.md")
    try:
        report = run_scan(data_home(), only=source)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return report


class SourceToggle(BaseModel):
    enabled: bool


@router.post("/sources/{name}/enabled")
def source_enabled(name: str, req: SourceToggle) -> dict[str, Any]:
    if name not in set(AGGREGATOR_SOURCES) | {"arbeitsagentur"}:
        raise HTTPException(400, "nur Aggregatoren und arbeitsagentur lassen sich umschalten; "
                                 "Firmen-Boards über ihre Slug-Liste in config.json")
    try:
        set_source_enabled(data_home(), name, req.enabled)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "source": name, "enabled": req.enabled}


class TrackRequest(BaseModel):
    job_id: str | None = None
    application_id: int | None = None
    status: str | None = Field(default=None)
    notes: str | None = None
    next_followup_at: str | None = None
    applied_at: str | None = None


@router.post("/track")
def track(req: TrackRequest) -> dict[str, Any]:
    followup_days = int((load_config(data_home()).get("tracker") or {}).get("followup_days", 7))
    with _store() as store:
        try:
            if req.application_id is not None:
                app = store.update_application(req.application_id, status=req.status, notes=req.notes,
                                               next_followup_at=req.next_followup_at,
                                               followup_days=followup_days,
                                               applied_at=req.applied_at)
            else:
                if not req.job_id:
                    raise ValueError("job_id or application_id required")
                app = store.create_application(req.job_id, status=req.status or "saved",
                                               notes=req.notes or "",
                                               next_followup_at=req.next_followup_at,
                                               followup_days=followup_days,
                                               applied_at=req.applied_at)
        except (KeyError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
    return {"application": app}


def _profile_view(profile: Profile) -> dict[str, Any]:
    return {
        "name": profile.name,
        "contact": profile.contact,
        "roles": profile.roles,
        "skills": profile.skills,
        "locations": profile.locations,
        "remote_ok": profile.remote_ok,
        "hybrid_ok": profile.hybrid_ok,
        "radius_km": profile.radius_km,
        "radius_origin": profile.radius_origin,
        "radius_center": profile.radius_center(),
        "experience": [{"title": e.title, "company": e.company, "period": e.period} for e in profile.experience],
        "education": profile.education,
        "languages": profile.languages,
        "summary": profile.summary,
    }


@router.get("/profile")
def get_profile() -> dict[str, Any]:
    home = data_home()
    path = profile_path(home)
    markdown = path.read_text(encoding="utf-8") if path.exists() else ""
    parsed = _profile_view(parse_profile(markdown)) if markdown else None
    suggestions = missing_suggestions(parse_profile(markdown)) if markdown else []
    return {"exists": path.exists(), "path": str(path), "markdown": markdown, "parsed": parsed,
            "suggestions": suggestions}


class SuggestionsRequest(BaseModel):
    keys: list[str]


@router.post("/profile/suggestions")
def add_profile_suggestions(req: SuggestionsRequest) -> dict[str, Any]:
    home = data_home()
    path = profile_path(home)
    if not path.exists():
        raise HTTPException(400, "no profile.md")
    markdown = path.read_text(encoding="utf-8")
    new_md, added = add_skills(markdown, req.keys)
    backup = ""
    if added:
        backup = write_profile(home, new_md)["backup"]
    return {"added": added, "backup": backup, "markdown": new_md,
            "suggestions": missing_suggestions(parse_profile(new_md)),
            "parsed": _profile_view(parse_profile(new_md))}


class ProfileRequest(BaseModel):
    markdown: str


@router.put("/profile")
def put_profile(req: ProfileRequest) -> dict[str, Any]:
    home = data_home()
    try:
        written = write_profile(home, req.markdown)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"saved": written["path"], "backup": written["backup"],
            "parsed": _profile_view(parse_profile(req.markdown))}


@router.post("/profile/cv")
async def import_cv(request: Request, filename: str = "") -> dict[str, Any]:
    """Raw CV bytes in the body (PDF/DOCX/TXT/MD); returns a draft profile, does not save it."""
    if not filename:
        raise HTTPException(400, "filename query parameter required")
    raw = await request.body()
    if not raw:
        raise HTTPException(400, "empty upload")
    try:
        return store_and_draft(data_home(), filename, raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# -- application drafts: resume + letter + e-mail, approve, send -----------

def _company_exists(home: Path) -> bool:
    return profile_path(home).exists()


def _draft_view(draft: dict[str, Any] | None) -> dict[str, Any] | None:
    if draft is None:
        return None
    folder = Path(draft.get("docs_dir") or "")
    draft = dict(draft)
    draft["files"] = {
        "resume_pdf": (folder / "resume.pdf").exists(),
        "cover_letter_pdf": bool(draft.get("cover_letter")) and (folder / "cover_letter.pdf").exists(),
    }
    return draft


@router.get("/drafts")
def drafts() -> dict[str, Any]:
    home = data_home()
    with _store() as store:
        items = [_draft_view(d) for d in store.list_drafts()]
        candidates = [dict(row) for row in store.conn.execute(
            "SELECT j.id, j.title, j.company, j.location, s.score FROM jobs j "
            "JOIN scores s ON s.job_id = j.id WHERE s.score >= 3 "
            "AND j.id NOT IN (SELECT job_id FROM drafts) "
            "ORDER BY s.score DESC, j.first_seen DESC LIMIT 8").fetchall()]
    cfg = load_config(home)
    return {
        "drafts": items,
        "candidates": candidates,
        "smtp": smtp_settings(home),
        "oauth": oauth_status(home),
        "auto_send_after_approve": bool((cfg.get("drafts") or {}).get("auto_send_after_approve")),
        "language": (cfg.get("documents") or {}).get("language") or "de",
    }


class DraftCreate(BaseModel):
    job_id: str
    language: str | None = None
    cover_letter: bool | None = None


@router.post("/drafts")
def draft_create(req: DraftCreate) -> dict[str, Any]:
    home = data_home()
    if not _company_exists(home):
        raise HTTPException(400, "no profile.md")
    try:
        with _store() as store:
            created = create_draft(home, store, req.job_id, language=req.language,
                                   cover_letter=req.cover_letter)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return _draft_view(created) or {}


class DraftUpdate(BaseModel):
    to_addr: str | None = None
    subject: str | None = None
    body: str | None = None


@router.patch("/drafts/{draft_id}")
def draft_update(draft_id: int, req: DraftUpdate) -> dict[str, Any]:
    with _store() as store:
        try:
            updated = store.update_draft(draft_id, to_addr=req.to_addr, subject=req.subject,
                                         body=req.body)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return _draft_view(updated) or {}


class DraftApprove(BaseModel):
    auto_send: bool | None = None


@router.post("/drafts/{draft_id}/approve")
def draft_approve(draft_id: int, req: DraftApprove | None = None) -> dict[str, Any]:
    req = req or DraftApprove()
    home = data_home()
    try:
        with _store() as store:
            result = approve_draft(home, store, draft_id, auto_send=req.auto_send)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DraftError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _draft_view(result) or {}


@router.post("/drafts/{draft_id}/send")
def draft_send(draft_id: int) -> dict[str, Any]:
    home = data_home()
    try:
        with _store() as store:
            result = send_draft(home, store, draft_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DraftError as exc:
        raise HTTPException(400, str(exc)) from exc
    except MailError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _draft_view(result) or {}


class DraftRegenerate(BaseModel):
    language: str | None = None
    cover_letter: bool | None = None


@router.post("/drafts/{draft_id}/regenerate")
def draft_regenerate(draft_id: int, req: DraftRegenerate | None = None) -> dict[str, Any]:
    req = req or DraftRegenerate()
    home = data_home()
    with _store() as store:
        draft = store.get_draft(draft_id)
        if not draft:
            raise HTTPException(404, "unbekannter Entwurf")
        try:
            result = create_draft(
                home, store, draft["job_id"],
                language=req.language if req.language is not None else draft["language"],
                cover_letter=(req.cover_letter if req.cover_letter is not None
                              else bool(draft["cover_letter"])),
            )
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
    return _draft_view(result) or {}


@router.get("/drafts/{draft_id}/file/{name}")
def draft_file_download(draft_id: int, name: str) -> FileResponse:
    with _store() as store:
        draft = store.get_draft(draft_id)
    if not draft:
        raise HTTPException(404, "unbekannter Entwurf")
    try:
        path = draft_file(draft, name)
    except DraftError as exc:
        raise HTTPException(404, str(exc)) from exc
    media = {"pdf": "application/pdf", "md": "text/markdown", "html": "text/html"}
    return FileResponse(str(path), media_type=media.get(path.suffix.lstrip("."), "application/octet-stream"),
                        filename=name)


class DraftSettings(BaseModel):
    auto_send_after_approve: bool


@router.post("/drafts/settings")
def draft_settings(req: DraftSettings) -> dict[str, Any]:
    home = data_home()
    raw = read_raw_config(home)
    section = raw.setdefault("drafts", {})
    section["auto_send_after_approve"] = bool(req.auto_send_after_approve)
    write_raw_config(home, raw)
    return {"ok": True, "auto_send_after_approve": req.auto_send_after_approve}


# -- optional aggregator API keys (values stay in local config.json) --------

@router.get("/sources/credentials")
def source_credentials_status() -> dict[str, Any]:
    return {"sources": source_credentials(data_home())}


class SourceKeys(BaseModel):
    app_id: str | None = None
    app_key: str | None = None
    api_key: str | None = None
    host: str | None = None


@router.post("/sources/{name}/keys")
def source_keys(name: str, req: SourceKeys) -> dict[str, Any]:
    values = {k: v for k, v in req.model_dump().items() if v is not None}
    home = data_home()
    try:
        stored = set_source_credentials(home, name, values)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "source": name, "set": stored}
