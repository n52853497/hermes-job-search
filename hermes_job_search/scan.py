"""Scan all configured sources into the local store.

One call reports per source: how many postings were found, how many were new,
how many were already known (cross-source duplicates included), how many alternate
places (variants) of a known posting were recorded, how many were filtered out by
the title filter, and any source errors. After storing, new postings get the
deterministic baseline score.

Source families (see ``sources/__init__.py``):
- company boards (greenhouse, ashby, lever, smartrecruiters, personio, recruitee)
  take a list of slugs in ``config.sources.<name>``
- aggregators (arbeitnow, remoteok, remotive, jobicy, weworkremotely, themuse,
  himalayas) are on unless ``enabled`` is false
- arbeitsagentur is opt-in via ``enabled``
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from . import scoring
from .agencies import agency_reason
from .config import data_home, db_path, load_config
from .profile import Profile, load_profile
from .sources import (
    AGGREGATOR_SOURCES,
    BOARD_SOURCES,
    SOURCES,
    adzuna,
    arbeitnow,
    arbeitsagentur,
    ashby,
    freehire,
    greenhouse,
    himalayas,
    jobicy,
    jsearch,
    lever,
    personio,
    recruitee,
    remoteok,
    remotive,
    smartrecruiters,
    themuse,
    weworkremotely,
)
from .sources.base import SourceError, http_json, http_text
from .store import Store, now_iso

BOARD_MODULES = {
    "greenhouse": greenhouse,
    "ashby": ashby,
    "lever": lever,
    "smartrecruiters": smartrecruiters,
    "personio": personio,
    "recruitee": recruitee,
}
AGGREGATOR_MODULES = {
    "arbeitnow": arbeitnow,
    "remoteok": remoteok,
    "remotive": remotive,
    "jobicy": jobicy,
    "weworkremotely": weworkremotely,
    "themuse": themuse,
    "himalayas": himalayas,
    "freehire": freehire,
    "adzuna": adzuna,
    "jsearch": jsearch,
}
# Sources that read plain text/XML feeds instead of JSON.
TEXT_SOURCES = {"personio", "weworkremotely"}


def _title_matches(title: str, profile: Profile) -> bool:
    terms = profile.all_terms()
    if not terms:
        return True
    return any(scoring.contains(term, title) for term in terms)


def score_unscored(store: Store, profile: Profile) -> int:
    """Compute the deterministic baseline for every job that has no score yet."""
    rows = store.list_jobs(unscored=True, limit=10000)
    count = 0
    for job in rows:
        full = store.get_job(job["id"]) or job
        result = scoring.score_job(full, profile)
        store.save_score(job["id"], result["score"], result["verdict"], result["reasons"],
                         result["gaps"], scorer="rules")
        count += 1
    return count


def _empty_stats() -> dict[str, Any]:
    return {"found": 0, "filtered": 0, "excluded_agencies": 0, "jobs": [], "errors": []}


def _agency_excluded(job: dict[str, Any], scan_cfg: dict[str, Any]) -> bool:
    return bool(scan_cfg.get("exclude_agencies")) and agency_reason(job) is not None


def _scan_ats(
    name: str,
    tokens: list[str],
    search_fn: Callable[..., list[dict[str, Any]]],
    profile: Profile,
    scan_cfg: dict[str, Any],
    fetch: Callable[..., Any],
) -> dict[str, Any]:
    stats = _empty_stats()
    for token in tokens:
        try:
            jobs = search_fn(token, profile, scan_cfg, fetch=fetch)
        except SourceError as exc:
            stats["errors"].append(f"{name}/{token}: {exc}")
            continue
        for job in jobs:
            if scan_cfg.get("title_filter", True) and not _title_matches(job.get("title", ""), profile):
                stats["filtered"] += 1
                continue
            if _agency_excluded(job, scan_cfg):
                stats["excluded_agencies"] += 1
                continue
            stats["found"] += 1
            stats["jobs"].append(job)
    return stats


def _scan_aggregator(
    name: str,
    module: Any,
    cfg: dict[str, Any],
    profile: Profile,
    scan_cfg: dict[str, Any],
    fetch: Callable[..., Any],
) -> dict[str, Any]:
    stats = _empty_stats()
    try:
        jobs = module.search(profile, cfg, fetch=fetch)
    except SourceError as exc:
        stats["errors"].append(f"{name}: {exc}")
        return stats
    for job in jobs:
        if scan_cfg.get("title_filter", True) and not _title_matches(job.get("title", ""), profile):
            stats["filtered"] += 1
            continue
        if _agency_excluded(job, scan_cfg):
            stats["excluded_agencies"] += 1
            continue
        stats["found"] += 1
        stats["jobs"].append(job)
    return stats


def backfill_details(
    home: Path | None = None,
    *,
    fetch: Callable[..., Any] = http_json,
    profile: Profile | None = None,
    min_chars: int = 200,
) -> dict[str, Any]:
    """Fetch full Bundesagentur descriptions for stored stubs, then rescore them.

    The BA search returns only a short teaser per job; every job that passed the
    first filter gets its full text during a scan. This repairs rows stored
    before that rule (or fetched while the detail endpoint was unreachable).
    """
    home = home or data_home()
    profile = profile or load_profile(home)
    updated = errored = 0
    rows: list[Any] = []
    with Store(db_path(home)) as store:
        rows = store.conn.execute(
            "SELECT id, source_id FROM jobs WHERE source='arbeitsagentur' "
            "AND source_id IS NOT NULL AND length(coalesce(description,'')) < ?",
            (min_chars,),
        ).fetchall()
        for row in rows:
            try:
                text = arbeitsagentur.detail(row["source_id"], fetch=fetch)
            except SourceError:
                errored += 1
                continue
            if text and len(text) > min_chars:
                store.conn.execute("UPDATE jobs SET description = ? WHERE id = ?", (text, row["id"]))
                store.conn.execute("DELETE FROM scores WHERE job_id = ?", (row["id"],))
                store.conn.commit()
                updated += 1
        scored = score_unscored(store, profile) if updated and profile else 0
    return {"candidates": len(rows), "updated": updated, "errors": errored, "rescored": scored}


def run_scan(
    home: Path | None = None,
    *,
    only: str | None = None,
    fetch: Callable[..., Any] = http_json,
    detail_fetch: Callable[..., Any] = http_json,
    text_fetch: Callable[..., Any] = http_text,
    store: Store | None = None,
    profile: Profile | None = None,
    config: dict[str, Any] | None = None,
    score_new: bool = True,
) -> dict[str, Any]:
    home = Path(home) if home else data_home()
    config = config or load_config(home)
    profile = profile if profile is not None else (load_profile(home) or Profile())
    own_store = store is None
    store = store or Store(db_path(home))

    if only and only not in SOURCES:
        raise ValueError(f"unknown source {only!r}; expected one of {', '.join(SOURCES)}")

    sources_cfg = config.get("sources") or {}
    scan_cfg = dict(config.get("scan") or {})
    wanted = {only} if only else set(SOURCES)

    report: dict[str, Any] = {
        "started_at": now_iso(),
        "sources": {},
        "new": 0,
        "duplicates": 0,
        "variants": 0,
        "excluded_agencies": 0,
        "errors": [],
        "scored": 0,
        "detail_fetches": 0,
    }

    batches: dict[str, dict[str, Any]] = {}
    for name in BOARD_SOURCES:
        tokens = list(sources_cfg.get(name) or [])
        if name in wanted and tokens:
            fetcher = text_fetch if name in TEXT_SOURCES else fetch
            batches[name] = _scan_ats(name, tokens, BOARD_MODULES[name].search, profile, scan_cfg, fetcher)
    for name in AGGREGATOR_SOURCES:
        cfg = dict(sources_cfg.get(name) or {})
        if name in wanted and cfg.get("enabled"):
            fetcher = text_fetch if name in TEXT_SOURCES else fetch
            batches[name] = _scan_aggregator(name, AGGREGATOR_MODULES[name], cfg, profile, scan_cfg, fetcher)
            if name == "freehire":
                batches[name]["_fetch_details"] = bool(cfg.get("fetch_details", True))

    ba_cfg = dict(sources_cfg.get("arbeitsagentur") or {})
    if "arbeitsagentur" in wanted and ba_cfg.get("enabled"):
        stats = _empty_stats()
        try:
            jobs = arbeitsagentur.search(ba_cfg, profile, scan_cfg, fetch=fetch)
        except SourceError as exc:
            stats["errors"].append(f"arbeitsagentur: {exc}")
            jobs = []
        for job in jobs:
            # The BA search already filters by keyword; no title filter here.
            if _agency_excluded(job, scan_cfg):
                stats["excluded_agencies"] += 1
                continue
            stats["found"] += 1
            stats["jobs"].append(job)
        stats["_fetch_details"] = bool(ba_cfg.get("fetch_details", True))
        batches["arbeitsagentur"] = stats

    for name, stats in batches.items():
        summary = {"found": stats["found"], "filtered": stats["filtered"],
                   "excluded_agencies": stats.get("excluded_agencies", 0), "new": 0,
                   "duplicates": 0, "variants": 0, "errors": list(stats["errors"])}
        report["excluded_agencies"] += summary["excluded_agencies"]
        for job in stats["jobs"]:
            try:
                result = store.upsert_job(job)
            except Exception as exc:  # one bad row must not kill the run
                summary["errors"].append(f"{name}: {type(exc).__name__}: {exc}")
                continue
            if result["created"]:
                summary["new"] += 1
                report["new"] += 1
                if (name == "arbeitsagentur" and stats.get("_fetch_details")
                        and job.get("source_id")):
                    try:
                        text = arbeitsagentur.detail(job["source_id"], fetch=detail_fetch)
                        report["detail_fetches"] += 1
                        if text:
                            store.conn.execute("UPDATE jobs SET description = ? WHERE id = ?",
                                               (text, result["id"]))
                            store.conn.commit()
                    except SourceError as exc:
                        summary["errors"].append(f"arbeitsagentur detail {job['source_id']}: {exc}")
                elif (name == "freehire" and stats.get("_fetch_details")
                        and job.get("source_id")):
                    try:
                        text = freehire.detail(job["source_id"], fetch=detail_fetch)
                        report["detail_fetches"] += 1
                        if text:
                            store.conn.execute("UPDATE jobs SET description = ? WHERE id = ?",
                                               (text, result["id"]))
                            store.conn.commit()
                    except SourceError as exc:
                        summary["errors"].append(f"freehire detail {job['source_id']}: {exc}")
            else:
                if result["duplicate"]:
                    summary["duplicates"] += 1
                    report["duplicates"] += 1
                if result.get("variant"):
                    summary["variants"] += 1
                    report["variants"] += 1
        report["sources"][name] = summary
        report["errors"].extend(summary["errors"])

    if score_new:
        report["scored"] = score_unscored(store, profile)

    report["finished_at"] = now_iso()
    report["day"] = date.today().isoformat()
    store.set_meta("last_scan", {k: v for k, v in report.items() if k != "sources"} | {
        "sources": {name: {k: v for k, v in s.items() if k != "errors"} | {"errors": len(s["errors"])}
                    for name, s in report["sources"].items()}})
    if own_store:
        store.close()
    return report
