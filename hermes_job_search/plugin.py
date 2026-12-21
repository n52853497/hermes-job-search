"""Hermes plugin: registers the ``job_search_*`` tools.

Handlers open the store per call (cheap, SQLite), return compact JSON so a big
posting description never floods the model context unless explicitly requested.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import data_home, db_path, ensure_home, load_config, profile_path
from .cv_import import store_and_draft, write_profile
from .documents import generate_documents
from .profile import TEMPLATE, load_profile
from .scan import run_scan, score_unscored
from .scoring import score_job
from .sources import AGGREGATOR_SOURCES, BOARD_SOURCES, SOURCES
from .store import STATUSES, Store

TOOLSET = "job_search"


def _json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def _store() -> Store:
    return Store(db_path(data_home()))


def _profile():
    profile = load_profile(data_home())
    if profile is None:
        return None
    return profile


def _result(ok: bool, **fields: Any) -> dict[str, Any]:
    return {"ok": ok, **fields}


def tool_status(params: dict[str, Any] | None = None, **_kw: Any) -> str:
    params = params or {}
    home = data_home()
    profile = load_profile(home)
    config = load_config(home)
    with _store() as store:
        stats = store.stats()
        followups = store.due_followups() if params.get("include_followups", True) else []
        recent = store.list_applications(limit=5)
    sources = config.get("sources") or {}
    return _json({
        **stats,
        "profile": bool(profile),
        "profile_name": profile.name if profile else "",
        "sources": _sources_summary(sources),
        "followups": followups[:10],
        "applications_recent": recent,
        "home": str(home),
    })


def _sources_summary(sources: dict[str, Any]) -> dict[str, Any]:
    """Boards as slug counts, aggregators/BA as on/off."""
    summary: dict[str, Any] = {}
    for name in BOARD_SOURCES:
        summary[name] = len(sources.get(name) or [])
    for name in AGGREGATOR_SOURCES:
        summary[name] = bool((sources.get(name) or {}).get("enabled"))
    summary["arbeitsagentur"] = bool((sources.get("arbeitsagentur") or {}).get("enabled"))
    return summary


def tool_scan(params: dict[str, Any] | None = None, **_kw: Any) -> str:
    params = params or {}
    home = data_home()
    if load_profile(home) is None:
        return _json(_result(False, error=f"Kein Profil unter {profile_path(home)}. Erst anlegen (job_search_profile init=true)."))
    try:
        report = run_scan(home, only=params.get("source"))
    except ValueError as exc:
        return _json(_result(False, error=str(exc)))
    return _json(_result(True, report=report))


def tool_jobs(params: dict[str, Any] | None = None, **_kw: Any) -> str:
    params = params or {}
    home = data_home()
    exclude = params.get("exclude_agencies")
    if exclude is None:
        exclude = bool((load_config(home).get("scan") or {}).get("exclude_agencies"))
    with _store() as store:
        jobs = store.list_jobs(
            min_score=params.get("min_score"),
            verdict=params.get("verdict"),
            unscored=bool(params.get("unscored", False)),
            limit=int(params.get("limit", 20)),
            exclude_agencies=bool(exclude),
        )
    return _json(_result(True, count=len(jobs), jobs=jobs))


def tool_get_job(params: dict[str, Any], **_kw: Any) -> str:
    job_id = str(params.get("job_id") or "")
    with _store() as store:
        job = store.get_job(job_id)
    if not job:
        return _json(_result(False, error=f"unbekannte Stelle {job_id!r}"))
    job["description"] = (job.get("description") or "")[: int(params.get("max_description_chars", 8000))]
    return _json(_result(True, job=job))


def tool_score(params: dict[str, Any] | None = None, **_kw: Any) -> str:
    params = params or {}
    home = data_home()
    profile = load_profile(home)
    if profile is None:
        return _json(_result(False, error="Kein Profil vorhanden"))

    with _store() as store:
        job_id = params.get("job_id")
        if job_id and params.get("score") is not None:
            if not store.get_job(job_id):
                return _json(_result(False, error=f"unbekannte Stelle {job_id!r}"))
            score = float(params["score"])
            if not 1.0 <= score <= 5.0:
                return _json(_result(False, error="score muss zwischen 1 und 5 liegen"))
            verdict = str(params.get("verdict") or ("apply" if score >= 4 else "consider" if score >= 3 else "skip"))
            store.save_score(job_id, score, verdict, params.get("reasons") or [],
                             params.get("gaps") or [], scorer="agent")
            return _json(_result(True, job=store.get_job(job_id)))

        if job_id:
            job = store.get_job(job_id)
            if not job:
                return _json(_result(False, error=f"unbekannte Stelle {job_id!r}"))
            result = score_job(job, profile)
            store.save_score(job_id, result["score"], result["verdict"], result["reasons"],
                             result["gaps"], scorer="rules")
            return _json(_result(True, job_id=job_id, **result))

        count = score_unscored(store, profile)
        return _json(_result(True, scored=count))


def tool_track(params: dict[str, Any] | None = None, **_kw: Any) -> str:
    params = params or {}
    home = data_home()
    followup_days = int((load_config(home).get("tracker") or {}).get("followup_days", 7))
    with _store() as store:
        app_id = params.get("application_id")
        try:
            if app_id is not None:
                app = store.update_application(
                    int(app_id), status=params.get("status"), notes=params.get("notes"),
                    next_followup_at=params.get("next_followup_at"), followup_days=followup_days)
            else:
                job_id = str(params.get("job_id") or "")
                if not job_id:
                    return _json(_result(False, error="job_id oder application_id angeben"))
                app = store.create_application(
                    job_id, status=str(params.get("status") or "saved"),
                    notes=str(params.get("notes") or ""),
                    next_followup_at=params.get("next_followup_at"),
                    followup_days=followup_days)
        except (KeyError, ValueError) as exc:
            return _json(_result(False, error=str(exc)))
        return _json(_result(True, application=app, statuses=STATUSES))


def tool_profile(params: dict[str, Any] | None = None, **_kw: Any) -> str:
    params = params or {}
    home = data_home()
    path = profile_path(home)
    cv_path = str(params.get("cv_path") or "").strip()
    if cv_path:
        src = Path(cv_path).expanduser()
        if not src.is_file():
            return _json(_result(False, error=f"Datei nicht gefunden: {src}"))
        try:
            draft = store_and_draft(home, src.name, src.read_bytes())
        except ValueError as exc:
            return _json(_result(False, error=str(exc)))
        if params.get("save", True):
            written = write_profile(home, draft["draft"])
            return _json(_result(True, saved=written["path"], backup=written["backup"],
                                cv=draft["saved"], hints=draft["hints"], parsed=draft["parsed"],
                                note="Entwurf aus dem Lebenslauf gespeichert — mit dem Nutzer prüfen."))
        return _json(_result(True, draft=draft["draft"], hints=draft["hints"], parsed=draft["parsed"]))
    markdown = params.get("markdown")
    if isinstance(markdown, str) and markdown.strip():
        try:
            written = write_profile(home, markdown)
        except ValueError as exc:
            return _json(_result(False, error=str(exc)))
        profile = load_profile(home)
        return _json(_result(True, saved=written["path"], backup=written["backup"],
                            name=profile.name if profile else ""))
    if params.get("init") and not path.exists():
        home.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE, encoding="utf-8")
        return _json(_result(True, created=str(path), hint="Platzhalter in profile.md durch echte Angaben ersetzen"))
    profile = load_profile(home)
    if profile is None:
        return _json(_result(False, error=(
            f"Kein Profil unter {path}. Mit job_search_profile init=true wird die Vorlage angelegt.")))
    return _json(_result(True, path=str(path), profile={
        "name": profile.name,
        "contact": profile.contact,
        "roles": profile.roles,
        "skills": profile.skills,
        "locations": profile.locations,
        "remote_ok": profile.remote_ok,
        "radius_km": profile.radius_km,
        "radius_origin": profile.radius_origin,
        "radius_center": profile.radius_center(),
        "excluded": profile.excluded,
        "summary": profile.summary,
        "experience": [{"title": e.title, "company": e.company, "period": e.period,
                        "bullets": e.bullets} for e in profile.experience],
        "education": profile.education,
        "languages": profile.languages,
        "projects": profile.projects,
    }))


def tool_document(params: dict[str, Any], **_kw: Any) -> str:
    job_id = str(params.get("job_id") or "")
    if not job_id:
        return _json(_result(False, error="job_id angeben"))
    try:
        with _store() as store:
            result = generate_documents(data_home(), store, job_id,
                                        language=params.get("language") or None,
                                        cover_letter=params.get("cover_letter"))
    except (KeyError, FileNotFoundError) as exc:
        return _json(_result(False, error=str(exc)))
    note = "Entwurf aus Profil-Fakten; vor dem Senden prüfen."
    if result["cover_letter"] is None and not result["cover_letter_requested"]:
        note += " Kein Anschreiben erzeugt: die Anzeige verlangt keines (cover_letter=true erzwingt es)."
    return _json(_result(True, **result, note=note))


def _schema(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": required or []},
    }


def _wrap(fn):
    def handler(params: dict[str, Any] | None = None, **kw: Any) -> str:
        try:
            return fn(params or {}, **kw)
        except Exception as exc:  # never leak a traceback into the conversation
            return _json(_result(False, error=f"{type(exc).__name__}: {exc}"))
    return handler


def register(ctx) -> None:
    ensure_home(data_home())

    ctx.register_tool(
        name="job_search_status",
        toolset=TOOLSET,
        schema=_schema("job_search_status",
                       "Job-search overview: counters, configured sources, due follow-ups, recent applications.",
                       {"include_followups": {"type": "boolean"}}),
        handler=_wrap(tool_status),
        description="Read job-search status and due follow-ups.",
    )
    ctx.register_tool(
        name="job_search_scan",
        toolset=TOOLSET,
        schema=_schema("job_search_scan",
                       "Scan configured public job sources (Greenhouse, Ashby, Lever, Bundesagentur) into the local store and score new postings.",
                       {"source": {"type": "string", "enum": list(SOURCES)}}),
        handler=_wrap(tool_scan),
        description="Scan job sources and store new postings.",
    )
    ctx.register_tool(
        name="job_search_jobs",
        toolset=TOOLSET,
        schema=_schema("job_search_jobs",
                       "List stored postings with score, verdict and tracker status. Filter by min_score, verdict or unscored.",
                       {"min_score": {"type": "number"}, "verdict": {"type": "string", "enum": ["apply", "consider", "skip"]},
                        "unscored": {"type": "boolean"}, "limit": {"type": "integer"},
                        "exclude_agencies": {"type": "boolean"}}),
        handler=_wrap(tool_jobs),
        description="List stored jobs with scores.",
    )
    ctx.register_tool(
        name="job_search_get_job",
        toolset=TOOLSET,
        schema=_schema("job_search_get_job",
                       "Read one posting including description (truncated to 8000 chars by default).",
                       {"job_id": {"type": "string"}, "max_description_chars": {"type": "integer"}},
                       ["job_id"]),
        handler=_wrap(tool_get_job),
        description="Read one posting with description.",
    )
    ctx.register_tool(
        name="job_search_score",
        toolset=TOOLSET,
        schema=_schema("job_search_score",
                       "Score postings. With job_id and score/reasons/gaps: store the agent's own judged score (1-5) with scorer=agent. "
                       "With job_id only: compute the deterministic baseline. With no job_id: score all unscored postings.",
                       {"job_id": {"type": "string"}, "score": {"type": "number"},
                        "verdict": {"type": "string", "enum": ["apply", "consider", "skip"]},
                        "reasons": {"type": "array", "items": {"type": "string"}},
                        "gaps": {"type": "array", "items": {"type": "string"}}}),
        handler=_wrap(tool_score),
        description="Score postings against the profile (rules or agent judgment).",
    )
    ctx.register_tool(
        name="job_search_track",
        toolset=TOOLSET,
        schema=_schema("job_search_track",
                       "Create or update an application in the tracker. Create needs job_id; update needs application_id. "
                       "Statuses: saved, draft, applied, interview, offer, rejected, withdrawn. "
                       "Setting applied without next_followup_at schedules a follow-up (default 7 days).",
                       {"job_id": {"type": "string"}, "application_id": {"type": "integer"},
                        "status": {"type": "string", "enum": STATUSES}, "notes": {"type": "string"},
                        "next_followup_at": {"type": "string", "description": "YYYY-MM-DD"}}),
        handler=_wrap(tool_track),
        description="Create or update a tracked application.",
    )
    ctx.register_tool(
        name="job_search_profile",
        toolset=TOOLSET,
        schema=_schema("job_search_profile",
                       "Read the parsed profile facts. With init=true and no profile yet, write the template "
                       "profile.md. With cv_path (PDF/DOCX/TXT/MD) draft profile.md from a CV (save=true by "
                       "default, backup kept). With markdown write that profile.md content verbatim.",
                       {"init": {"type": "boolean"},
                        "cv_path": {"type": "string"},
                        "save": {"type": "boolean"},
                        "markdown": {"type": "string"}}),
        handler=_wrap(tool_profile),
        description="Read profile facts, import a CV into profile.md, or write profile.md.",
    )
    ctx.register_tool(
        name="job_search_document",
        toolset=TOOLSET,
        schema=_schema("job_search_document",
                       "Generate a tailored resume and cover letter (Markdown, HTML, PDF) for a job from profile facts only.",
                       {"job_id": {"type": "string"},
                        "language": {"type": "string", "enum": ["de", "en"],
                                     "description": "Dokumentensprache (Default: config documents.language)"},
                        "cover_letter": {"type": "boolean",
                                         "description": "Anschreiben erzwingen (true) oder weglassen (false); "
                                                        "Default: nur wenn die Anzeige es verlangt"}},
                       ["job_id"]),
        handler=_wrap(tool_document),
        description="Generate resume and cover letter drafts for a job.",
    )
