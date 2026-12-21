"""Command line for hermes-job-search (same code path as the plugin tools)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import data_home, db_path, ensure_home, load_config, profile_path
from .cv_import import store_and_draft, write_profile
from .documents import generate_documents
from .profile import TEMPLATE, load_profile, parse_profile
from .scan import backfill_details, run_scan, score_unscored
from .scoring import score_job
from .sources import SOURCES
from .store import STATUSES, Store
from .suggestions import add_skills, missing_suggestions

OUT = lambda payload: print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))  # noqa: E731


def _store() -> Store:
    return Store(db_path(data_home()))


def cmd_status(_args: argparse.Namespace) -> int:
    home = data_home()
    profile = load_profile(home)
    config = load_config(home)
    with _store() as store:
        stats = store.stats()
        followups = store.due_followups()
    OUT({
        **stats,
        "profile": str(profile_path(home)) if profile else None,
        "home": str(home),
        "sources": {k: (len(v) if isinstance(v, list) else bool(v.get("enabled"))) for k, v in (config["sources"] or {}).items()},
        "followups": followups,
    })
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    home = data_home()
    path = profile_path(home)
    if getattr(args, "from_cv", None):
        src = Path(args.from_cv).expanduser()
        if not src.is_file():
            OUT({"ok": False, "error": f"Datei nicht gefunden: {src}"})
            return 1
        try:
            draft = store_and_draft(home, src.name, src.read_bytes())
        except ValueError as exc:
            OUT({"ok": False, "error": str(exc)})
            return 1
        written = write_profile(home, draft["draft"])
        parsed_draft = parse_profile(draft["draft"])
        OUT({"ok": True, "saved": written["path"], "backup": written["backup"],
             "cv": draft["saved"], "chars": draft["chars"], "hints": draft["hints"],
             "parsed": draft["parsed"], "suggestions": missing_suggestions(parsed_draft)})
        return 0
    if getattr(args, "interview", False):
        profile = load_profile(home)
        if profile is None:
            OUT({"ok": False, "error": f"kein Profil unter {path}"})
            return 1
        pending = missing_suggestions(profile)
        accepted: list[str] = []
        for item in pending:
            try:
                answer = input(f"{item['label']} ({item['why']})? [j/N] ").strip().lower()
            except EOFError:
                break
            if answer in {"j", "ja", "y", "yes"}:
                accepted.append(item["key"])
        new_md, added = add_skills(path.read_text(encoding="utf-8"), accepted)
        backup = ""
        if added:
            backup = write_profile(home, new_md)["backup"]
        OUT({"ok": True, "asked": [i["label"] for i in pending], "added": added, "backup": backup})
        return 0
    if args.init:
        ensure_home(home)
        if path.exists():
            OUT({"ok": False, "error": f"{path} existiert bereits"})
            return 1
        path.write_text(TEMPLATE, encoding="utf-8")
        OUT({"ok": True, "created": str(path)})
        return 0
    profile = load_profile(home)
    if profile is None:
        OUT({"ok": False, "error": f"kein Profil unter {path}; 'profile init' legt die Vorlage an"})
        return 1
    OUT({
        "name": profile.name, "roles": profile.roles, "skills": profile.skills,
        "locations": profile.locations, "remote_ok": profile.remote_ok,
        "radius_km": profile.radius_km, "radius_origin": profile.radius_origin,
        "radius_center": profile.radius_center(), "excluded": profile.excluded,
        "suggestions": missing_suggestions(profile),
        "experience": [f"{e.title} | {e.company} | {e.period}" for e in profile.experience],
        "education": profile.education, "languages": profile.languages,
    })
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    home = data_home()
    if load_profile(home) is None:
        OUT({"ok": False, "error": f"kein Profil unter {profile_path(home)}"})
        return 1
    report = run_scan(home, only=args.source)
    OUT(report)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    exclude = bool((load_config(data_home()).get("scan") or {}).get("exclude_agencies"))
    if args.all_agencies:
        exclude = False
    with _store() as store:
        jobs = store.list_jobs(min_score=args.min_score, verdict=args.verdict,
                               unscored=args.unscored, limit=args.limit,
                               exclude_agencies=exclude)
    for job in jobs:
        score = job.get("score")
        score_txt = f"{score:.1f}" if score is not None else "-"
        print(f"{job['id']}  {score_txt:>3}  {job.get('verdict') or '-':<8}  "
              f"{(job.get('company') or '')[:24]:<24}  {(job.get('title') or '')[:60]}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    with _store() as store:
        job = store.get_job(args.job_id)
    if not job:
        OUT({"ok": False, "error": f"unbekannte Stelle {args.job_id!r}"})
        return 1
    job["description"] = (job.get("description") or "")[: args.max_chars]
    OUT(job)
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    home = data_home()
    profile = load_profile(home)
    if profile is None:
        OUT({"ok": False, "error": "kein Profil vorhanden"})
        return 1
    with _store() as store:
        if args.job_id:
            job = store.get_job(args.job_id)
            if not job:
                OUT({"ok": False, "error": f"unbekannte Stelle {args.job_id!r}"})
                return 1
            result = score_job(job, profile)
            store.save_score(args.job_id, result["score"], result["verdict"], result["reasons"],
                             result["gaps"], scorer="rules")
            OUT({"job_id": args.job_id, **result})
            return 0
        if getattr(args, "all", False):
            store.conn.execute("DELETE FROM scores WHERE scorer != 'agent'")
            store.conn.commit()
        count = score_unscored(store, profile)
    OUT({"scored": count})
    return 0


def cmd_track(args: argparse.Namespace) -> int:
    followup_days = int((load_config(data_home()).get("tracker") or {}).get("followup_days", 7))
    with _store() as store:
        try:
            if args.application_id is not None:
                app = store.update_application(args.application_id, status=args.status, notes=args.notes,
                                               next_followup_at=args.followup, followup_days=followup_days)
            else:
                app = store.create_application(args.job_id, status=args.status or "saved",
                                               notes=args.notes or "", next_followup_at=args.followup,
                                               followup_days=followup_days)
        except (KeyError, ValueError) as exc:
            OUT({"ok": False, "error": str(exc)})
            return 1
    OUT(app)
    return 0


def cmd_followups(args: argparse.Namespace) -> int:
    with _store() as store:
        OUT(store.due_followups(args.on))
    return 0


def cmd_document(args: argparse.Namespace) -> int:
    try:
        with _store() as store:
            cover = {"ja": True, "yes": True, "nein": False, "no": False}.get(
                (getattr(args, "cover_letter", "") or "auto").lower())
            OUT(generate_documents(data_home(), store, args.job_id, language=args.lang,
                                   cover_letter=cover))
    except (KeyError, FileNotFoundError) as exc:
        OUT({"ok": False, "error": str(exc)})
        return 1
    return 0


def cmd_details(_args: argparse.Namespace) -> int:
    try:
        OUT(backfill_details(data_home()))
    except ValueError as exc:
        OUT({"ok": False, "error": str(exc)})
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hermes-job-search", description="Local-first job search")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="counters, sources, due follow-ups").set_defaults(func=cmd_status)

    p = sub.add_parser("profile", help="show parsed profile, create the template or import a CV")
    p.add_argument("--init", action="store_true", help="write profile.md template if missing")
    p.add_argument("--from-cv", metavar="PATH", help="draft profile.md from a CV (PDF/DOCX/TXT/MD), backup kept")
    p.add_argument("--interview", action="store_true",
                   help="ask for routine skills a CV usually omits (agile, git, CI/CD, tests)")
    p.set_defaults(func=cmd_profile)

    p = sub.add_parser("scan", help="scan configured sources")
    p.add_argument("--source", choices=list(SOURCES))
    p.set_defaults(func=cmd_scan)

    sub.add_parser("details", help="fetch missing Bundesagentur descriptions and rescore").set_defaults(
        func=cmd_details)

    p = sub.add_parser("list", help="list stored jobs")
    p.add_argument("--min-score", type=float)
    p.add_argument("--verdict", choices=["apply", "consider", "skip"])
    p.add_argument("--unscored", action="store_true")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--all-agencies", action="store_true",
                   help="show agency postings even when scan.exclude_agencies is on")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="show one job")
    p.add_argument("job_id")
    p.add_argument("--max-chars", type=int, default=4000)
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("score", help="score one job or all unscored")
    p.add_argument("job_id", nargs="?")
    p.add_argument("--all", action="store_true", help="rescore every job (keeps agent scores)")
    p.set_defaults(func=cmd_score)

    p = sub.add_parser("track", help="create or update an application")
    p.add_argument("job_id", nargs="?")
    p.add_argument("--application-id", type=int)
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--notes")
    p.add_argument("--followup", help="YYYY-MM-DD")
    p.set_defaults(func=cmd_track)

    p = sub.add_parser("followups", help="due follow-ups")
    p.add_argument("--on", help="YYYY-MM-DD (default today)")
    p.set_defaults(func=cmd_followups)

    p = sub.add_parser("document", help="generate resume + cover letter")
    p.add_argument("job_id")
    p.add_argument("--lang", choices=["de", "en"], default=None,
                   help="document language (default: config documents.language)")
    p.add_argument("--cover-letter", choices=["auto", "ja", "nein"], default="auto",
                   help="Anschreiben: auto = nur wenn die Anzeige es verlangt (Default)")
    p.set_defaults(func=cmd_document)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
