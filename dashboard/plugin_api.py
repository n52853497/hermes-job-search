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
from pydantic import BaseModel, Field  # noqa: E402

from hermes_job_search.config import (  # noqa: E402
    data_home,
    db_path,
    load_config,
    profile_path,
    set_source_enabled,
)
from hermes_job_search.cv_import import store_and_draft, write_profile  # noqa: E402
from hermes_job_search.documents import cover_letter_requested, generate_documents  # noqa: E402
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
         unscored: bool = False, limit: int = 100) -> dict[str, Any]:
    with _store() as store:
        rows = store.list_jobs(min_score=min_score, verdict=verdict, unscored=unscored, limit=limit)
    return {"jobs": rows, "count": len(rows)}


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


@router.post("/track")
def track(req: TrackRequest) -> dict[str, Any]:
    followup_days = int((load_config(data_home()).get("tracker") or {}).get("followup_days", 7))
    with _store() as store:
        try:
            if req.application_id is not None:
                app = store.update_application(req.application_id, status=req.status, notes=req.notes,
                                               next_followup_at=req.next_followup_at,
                                               followup_days=followup_days)
            else:
                if not req.job_id:
                    raise ValueError("job_id or application_id required")
                app = store.create_application(req.job_id, status=req.status or "saved",
                                               notes=req.notes or "",
                                               next_followup_at=req.next_followup_at,
                                               followup_days=followup_days)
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
