"""SQLite store for jobs, scores and applications.

One file (``state.db``) in the data home. Writes are small and transactional;
``Store`` takes a path so tests run against a temporary file.

Tables
------
jobs          one row per posting (deduplicated by fingerprint)
scores        one current score per job (deterministic or agent-provided)
applications  the tracker: status, notes, next follow-up
job_variants  alternate postings of the same job (other boards/URLs), kept per job
meta          key/value bookkeeping (last scan)
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from .agencies import is_agency

STATUSES = ["saved", "draft", "applied", "interview", "offer", "rejected", "withdrawn"]

_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _valid_day(value: str) -> str:
    """Validate an ISO calendar date (YYYY-MM-DD) passed in from CLI/API."""
    if not isinstance(value, str) or not _DAY_RE.match(value):
        raise ValueError(f"invalid date {value!r}; expected YYYY-MM-DD")
    date.fromisoformat(value)
    return value

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    remote INTEGER,
    posted_at TEXT NOT NULL DEFAULT '',
    salary TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    fingerprint TEXT NOT NULL UNIQUE,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);

CREATE TABLE IF NOT EXISTS scores (
    job_id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
    score REAL NOT NULL,
    verdict TEXT NOT NULL,
    reasons TEXT NOT NULL DEFAULT '[]',
    gaps TEXT NOT NULL DEFAULT '[]',
    scorer TEXT NOT NULL DEFAULT 'rules',
    scored_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'saved',
    notes TEXT NOT NULL DEFAULT '',
    applied_at TEXT,
    next_followup_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_applications_job ON applications(job_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_variants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    source TEXT NOT NULL DEFAULT '',
    source_id TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    UNIQUE(job_id, source, source_id, url)
);
CREATE INDEX IF NOT EXISTS idx_job_variants_job ON job_variants(job_id);

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
    language TEXT NOT NULL DEFAULT 'de',
    to_addr TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    cover_letter INTEGER NOT NULL DEFAULT 0,
    docs_dir TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    approved_at TEXT,
    sent_at TEXT,
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_drafts_status ON drafts(status);
"""

DRAFT_STATUSES = ["draft", "approved", "sent", "failed"]


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _norm(text: str) -> str:
    value = (text or "").lower()
    # Drop gender markers so "Java Entwickler (m/w/d)" and "Java Entwickler" share one identity.
    value = re.sub(r"\((?:[mwdfx]\s*[/|,]\s*){1,2}[mwdfx]\)", " ", value)
    value = re.sub(r"\b(?:all|any)\s+genders?\b|\b(m|w|d|f|x)\s*/\s*(m|w|d)\s*/\s*(m|w|d)\b|\bdivers\b",
                   " ", value)
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def job_fingerprint(company: str, title: str) -> str:
    """Cross-source identity: same company + same title counts as one posting."""
    return hashlib.sha1(f"{_norm(company)}|{_norm(title)}".encode()).hexdigest()


def job_id_for(source: str, source_id: str, url: str = "", company: str = "", title: str = "") -> str:
    key = f"{source}:{source_id}" if source_id else f"{source}:{url or _norm(company + title)}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- jobs -------------------------------------------------------------

    def upsert_job(self, job: dict[str, Any]) -> dict[str, Any]:
        """Insert or refresh a posting. Returns ``{"id", "created", "duplicate", "variant"}``.

        A posting with the same company+title fingerprint that was already seen
        (same source reposted, or another board/URL) is not inserted twice; the
        existing row is refreshed, the other place is kept in ``job_variants``
        and the call is reported as ``duplicate=True`` (``variant=True`` when the
        posting came from a different board or URL than the stored primary).
        """
        company = str(job.get("company") or "").strip()
        title = str(job.get("title") or "").strip()
        fingerprint = job_fingerprint(company, title)
        existing = self.conn.execute(
            "SELECT id, source, source_id, url FROM jobs WHERE fingerprint = ?", (fingerprint,)
        ).fetchone()

        now = now_iso()
        if existing:
            job_source = str(job.get("source") or "")
            job_source_id = str(job.get("source_id") or "")
            job_url = str(job.get("url") or "")
            is_variant = bool(
                job_source != existing["source"]
                or (job_url and job_url != existing["url"])
                or (job_source_id and job_source_id != existing["source_id"])
            )
            self.conn.execute(
                "UPDATE jobs SET last_seen = ?, url = COALESCE(NULLIF(?, ''), url), "
                "description = CASE WHEN length(?) > length(description) THEN ? ELSE description END, "
                "salary = COALESCE(NULLIF(?, ''), salary) WHERE id = ?",
                (now, job_url, job.get("description") or "", job.get("description") or "",
                 job.get("salary") or "", existing["id"]),
            )
            if is_variant:
                self._record_variant(existing["id"], job, now)
            self.conn.commit()
            return {"id": existing["id"], "created": False, "duplicate": is_variant, "variant": is_variant}

        jid = job_id_for(str(job.get("source") or ""), str(job.get("source_id") or ""),
                         str(job.get("url") or ""), company, title)
        self.conn.execute(
            "INSERT INTO jobs (id, source, source_id, url, title, company, location, remote, "
            "posted_at, salary, description, fingerprint, first_seen, last_seen) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                jid, str(job.get("source") or ""), str(job.get("source_id") or ""),
                str(job.get("url") or ""), title, company, str(job.get("location") or ""),
                None if job.get("remote") is None else int(bool(job.get("remote"))),
                str(job.get("posted_at") or ""), str(job.get("salary") or ""),
                str(job.get("description") or ""), fingerprint, now, now,
            ),
        )
        self.conn.commit()
        return {"id": jid, "created": True, "duplicate": False, "variant": False}

    def _record_variant(self, job_id: str, job: dict[str, Any], now: str) -> None:
        """Keep an alternate posting (board/URL/title) of an already stored job."""
        self.conn.execute(
            "INSERT INTO job_variants (job_id, source, source_id, url, title, location, first_seen, last_seen) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(job_id, source, source_id, url) DO UPDATE SET last_seen = excluded.last_seen",
            (job_id, str(job.get("source") or ""), str(job.get("source_id") or ""),
             str(job.get("url") or ""), str(job.get("title") or ""), str(job.get("location") or ""),
             now, now),
        )

    def get_variants(self, job_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT source, source_id, url, title, location, first_seen, last_seen "
            "FROM job_variants WHERE job_id = ? ORDER BY first_seen ASC, id ASC", (job_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT j.*, s.score, s.verdict, s.reasons, s.gaps, s.scorer, s.scored_at "
            "FROM jobs j LEFT JOIN scores s ON s.job_id = j.id WHERE j.id = ?",
            (job_id,),
        ).fetchone()
        if not row:
            return None
        job = self._job_row(row)
        job["variants"] = self.get_variants(job_id)
        return job

    def _job_row(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        if d.get("remote") is not None:
            d["remote"] = bool(d["remote"])
        for key in ("reasons", "gaps"):
            if key in d and d[key] is not None:
                try:
                    d[key] = json.loads(d[key])
                except (TypeError, ValueError):
                    d[key] = []
        return d

    def list_jobs(
        self,
        *,
        min_score: float | None = None,
        max_score: float | None = None,
        verdict: str | None = None,
        unscored: bool = False,
        query: str | None = None,
        limit: int = 50,
        offset: int = 0,
        exclude_agencies: bool = False,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        args: list[Any] = []
        if unscored:
            where.append("s.job_id IS NULL")
        q = (query or "").strip()
        if q:
            term = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            cols = ("j.title", "j.company", "j.location", "j.source", "j.description")
            where.append("(" + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in cols) + ")")
            args.extend([term] * len(cols))
        if min_score is not None:
            where.append("s.score >= ?")
            args.append(min_score)
        if max_score is not None:
            where.append("s.score <= ?")
            args.append(max_score)
        if verdict:
            where.append("s.verdict = ?")
            args.append(verdict)
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        sql = (
            "SELECT j.*, s.score, s.verdict, s.reasons, s.gaps, s.scorer, s.scored_at, "
            "(SELECT id FROM applications a WHERE a.job_id = j.id ORDER BY a.id DESC LIMIT 1) AS application_id, "
            "(SELECT status FROM applications a WHERE a.job_id = j.id ORDER BY a.id DESC LIMIT 1) AS application_status, "
            "(SELECT COUNT(*) FROM job_variants v WHERE v.job_id = j.id) AS variant_count "
            f"FROM jobs j LEFT JOIN scores s ON s.job_id = j.id {clause} "
            "ORDER BY COALESCE(s.score, 0) DESC, j.posted_at DESC, j.first_seen DESC"
        )
        if exclude_agencies:
            rows = self.conn.execute(sql, args).fetchall()
        else:
            rows = self.conn.execute(sql + " LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
        out = []
        for row in rows:
            d = self._job_row(row)
            if exclude_agencies and is_agency(d):
                continue
            d.pop("description", None)  # list views stay compact
            out.append(d)
        if exclude_agencies:
            out = out[offset:offset + limit]
        return out

    def count_jobs(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])

    # -- scores -----------------------------------------------------------

    def save_score(self, job_id: str, score: float, verdict: str, reasons: Iterable[str] = (),
                   gaps: Iterable[str] = (), scorer: str = "rules") -> None:
        self.conn.execute(
            "INSERT INTO scores (job_id, score, verdict, reasons, gaps, scorer, scored_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(job_id) DO UPDATE SET score=excluded.score, verdict=excluded.verdict, "
            "reasons=excluded.reasons, gaps=excluded.gaps, scorer=excluded.scorer, scored_at=excluded.scored_at",
            (job_id, float(score), verdict, json.dumps(list(reasons), ensure_ascii=False),
             json.dumps(list(gaps), ensure_ascii=False), scorer, now_iso()),
        )
        self.conn.commit()

    # -- applications -----------------------------------------------------

    def create_application(self, job_id: str, status: str = "saved", notes: str = "",
                           next_followup_at: str | None = None,
                           followup_days: int = 7,
                           applied_at: str | None = None) -> dict[str, Any]:
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}; expected one of {STATUSES}")
        if not self.get_job(job_id):
            raise KeyError(f"unknown job {job_id!r}")
        stamp = now_iso()
        day = _valid_day(applied_at) if applied_at else None
        if status == "applied" and not day:
            day = stamp[:10]
        if status != "applied":
            day = None
        if status == "applied" and not next_followup_at:
            base = date.fromisoformat(day) if day else date.today()
            next_followup_at = (base + timedelta(days=followup_days)).isoformat()
        cur = self.conn.execute(
            "INSERT INTO applications (job_id, status, notes, applied_at, next_followup_at, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (job_id, status, notes, applied_at, next_followup_at, stamp, stamp),
        )
        self.conn.commit()
        return self.get_application(int(cur.lastrowid))

    def get_application(self, app_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
        return dict(row) if row else None

    def update_application(self, app_id: int, *, status: str | None = None, notes: str | None = None,
                           next_followup_at: str | None = None,
                           followup_days: int = 7,
                           applied_at: str | None = None) -> dict[str, Any]:
        app = self.get_application(app_id)
        if not app:
            raise KeyError(f"unknown application {app_id}")
        if status is not None and status not in STATUSES:
            raise ValueError(f"unknown status {status!r}; expected one of {STATUSES}")
        stamp = now_iso()
        new_status = status or app["status"]
        day = app["applied_at"]
        if applied_at is not None:
            day = _valid_day(applied_at)
        followup = next_followup_at if next_followup_at is not None else app["next_followup_at"]
        if new_status == "applied":
            day = day or stamp[:10]
            if next_followup_at is None and not app["next_followup_at"]:
                base = date.fromisoformat(day) if day else date.today()
                followup = (base + timedelta(days=followup_days)).isoformat()
        if new_status in ("rejected", "withdrawn", "offer"):
            followup = None
        self.conn.execute(
            "UPDATE applications SET status = ?, notes = ?, applied_at = ?, next_followup_at = ?, updated_at = ? "
            "WHERE id = ?",
            (new_status, notes if notes is not None else app["notes"], day, followup, stamp, app_id),
        )
        self.conn.commit()
        return self.get_application(app_id)

    def list_applications(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = (
            "SELECT a.*, j.title, j.company, j.url, j.location, s.score "
            "FROM applications a JOIN jobs j ON j.id = a.job_id "
            "LEFT JOIN scores s ON s.job_id = j.id "
        )
        args: list[Any] = []
        if status:
            sql += "WHERE a.status = ? "
            args.append(status)
        sql += "ORDER BY a.updated_at DESC LIMIT ?"
        args.append(limit)
        return [dict(row) for row in self.conn.execute(sql, args).fetchall()]

    def due_followups(self, on: str | None = None) -> list[dict[str, Any]]:
        day = on or date.today().isoformat()
        rows = self.conn.execute(
            "SELECT a.*, j.title, j.company, j.url FROM applications a JOIN jobs j ON j.id = a.job_id "
            "WHERE a.next_followup_at IS NOT NULL AND a.next_followup_at != '' "
            "AND a.next_followup_at <= ? AND a.status IN ('applied', 'interview', 'draft', 'saved') "
            "ORDER BY a.next_followup_at ASC",
            (day,),
        ).fetchall()
        return [dict(row) for row in rows]

    # -- application drafts (resume + letter + email) ---------------------

    def get_draft(self, draft_id: int) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT d.*, j.title, j.company, j.url, j.location, j.source, s.score "
            "FROM drafts d JOIN jobs j ON j.id = d.job_id "
            "LEFT JOIN scores s ON s.job_id = j.id WHERE d.id = ?", (draft_id,)).fetchone()
        return dict(row) if row else None

    def get_draft_for_job(self, job_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT id FROM drafts WHERE job_id = ?", (job_id,)).fetchone()
        return self.get_draft(int(row["id"])) if row else None

    def list_drafts(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT d.*, j.title, j.company, j.url, j.location, j.source, s.score "
            "FROM drafts d JOIN jobs j ON j.id = d.job_id "
            "LEFT JOIN scores s ON s.job_id = j.id "
            "ORDER BY CASE d.status WHEN 'approved' THEN 0 WHEN 'draft' THEN 1 "
            "WHEN 'failed' THEN 2 ELSE 3 END, d.updated_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def upsert_draft(self, job_id: str, *, to_addr: str = "", subject: str = "", body: str = "",
                     language: str = "de", cover_letter: bool = False,
                     docs_dir: str = "") -> dict[str, Any]:
        """Create the draft for a job or replace its content (status back to draft)."""
        if not self.get_job(job_id):
            raise KeyError(f"unknown job {job_id!r}")
        stamp = now_iso()
        existing = self.conn.execute("SELECT * FROM drafts WHERE job_id = ?", (job_id,)).fetchone()
        if existing:
            if existing["status"] == "sent":
                raise ValueError("Entwurf wurde bereits gesendet")
            self.conn.execute(
                "UPDATE drafts SET language = ?, to_addr = ?, subject = ?, body = ?, "
                "cover_letter = ?, docs_dir = ?, status = 'draft', approved_at = NULL, "
                "error = '', updated_at = ? WHERE id = ?",
                (language, to_addr, subject, body, int(bool(cover_letter)), docs_dir, stamp,
                 existing["id"]),
            )
            draft_id = int(existing["id"])
        else:
            cur = self.conn.execute(
                "INSERT INTO drafts (job_id, language, to_addr, subject, body, cover_letter, "
                "docs_dir, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
                (job_id, language, to_addr, subject, body, int(bool(cover_letter)), docs_dir,
                 stamp, stamp),
            )
            draft_id = int(cur.lastrowid)
        self.conn.commit()
        return self.get_draft(draft_id)

    def update_draft(self, draft_id: int, *, to_addr: str | None = None,
                     subject: str | None = None, body: str | None = None) -> dict[str, Any]:
        draft = self.get_draft(draft_id)
        if not draft:
            raise KeyError(f"unknown draft {draft_id}")
        if draft["status"] == "sent":
            raise ValueError("Entwurf wurde bereits gesendet")
        stamp = now_iso()
        self.conn.execute(
            "UPDATE drafts SET to_addr = ?, subject = ?, body = ?, status = 'draft', "
            "approved_at = NULL, error = '', updated_at = ? WHERE id = ?",
            (to_addr if to_addr is not None else draft["to_addr"],
             subject if subject is not None else draft["subject"],
             body if body is not None else draft["body"], stamp, draft_id),
        )
        self.conn.commit()
        return self.get_draft(draft_id)

    def set_draft_status(self, draft_id: int, status: str, error: str = "") -> dict[str, Any]:
        if status not in DRAFT_STATUSES:
            raise ValueError(f"unknown draft status {status!r}; expected one of {DRAFT_STATUSES}")
        draft = self.get_draft(draft_id)
        if not draft:
            raise KeyError(f"unknown draft {draft_id}")
        stamp = now_iso()
        approved_at = draft["approved_at"] if draft["approved_at"] else None
        sent_at = draft["sent_at"]
        if status == "approved":
            approved_at = approved_at or stamp
        if status == "sent":
            sent_at = stamp
        self.conn.execute(
            "UPDATE drafts SET status = ?, error = ?, approved_at = ?, sent_at = ?, updated_at = ? "
            "WHERE id = ?", (status, error, approved_at, sent_at, stamp, draft_id),
        )
        self.conn.commit()
        return self.get_draft(draft_id)

    # -- meta -------------------------------------------------------------

    def set_meta(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )
        self.conn.commit()

    def get_meta(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except ValueError:
            return default

    def stats(self) -> dict[str, Any]:
        jobs = self.count_jobs()
        scored = int(self.conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0])
        by_verdict = {row["verdict"]: int(row["n"]) for row in self.conn.execute(
            "SELECT verdict, COUNT(*) AS n FROM scores GROUP BY verdict").fetchall()}
        by_status = {row["status"]: int(row["n"]) for row in self.conn.execute(
            "SELECT status, COUNT(*) AS n FROM applications GROUP BY status").fetchall()}
        return {
            "jobs": jobs,
            "variants": int(self.conn.execute("SELECT COUNT(*) FROM job_variants").fetchone()[0]),
            "scored": scored,
            "by_verdict": by_verdict,
            "applications": sum(by_status.values()),
            "by_status": by_status,
            "due_followups": len(self.due_followups()),
            "last_scan": self.get_meta("last_scan"),
        }
