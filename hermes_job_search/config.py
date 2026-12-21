"""Paths and configuration for the local job-search store.

Everything lives under one data home (``JOB_SEARCH_HOME``, default
``~/.hermes/job-search``):

    profile.md      human-authored facts (source of truth, git-diffable)
    config.json     sources + scan settings
    state.db        SQLite: jobs, scores, applications
    documents/      generated resumes and cover letters

Tests point ``JOB_SEARCH_HOME`` at a temporary directory and never touch the
real data home.
"""

from __future__ import annotations

import copy
import json
import os
import time
from pathlib import Path
from typing import Any

HOME_ENV = "JOB_SEARCH_HOME"

DEFAULT_CONFIG: dict[str, Any] = {
    "sources": {
        # Company board tokens, e.g. "stripe" for boards.greenhouse.io/stripe
        "greenhouse": [],
        # Ashby organisation slugs, e.g. "ramp" for jobs.ashbyhq.com/ramp
        "ashby": [],
        # Lever company slugs, e.g. "leverdemo" for jobs.lever.co/leverdemo
        "lever": [],
        "arbeitsagentur": {
            # Unofficial endpoint (no official API). Off until the operator opts in;
            # see README "Bundesagentur für Arbeit".
            "enabled": False,
            "was": [],
            "wo": "",
            "umkreis": 25,
            "veroeffentlichtseit": 30,
            "angebotsart": 1,
            "size": 100,
            "max_pages": 1,
            "fetch_details": True,
        },
        # Further company boards (slugs, like greenhouse/ashby/lever).
        "smartrecruiters": [],
        "personio": [],
        "recruitee": [],
        # Aggregators with public, no-key endpoints; enabled by default.
        "arbeitnow": {"enabled": True, "max_pages": 2},
        "remoteok": {"enabled": True},
        "remotive": {"enabled": True},
        "jobicy": {"enabled": True, "count": 100},
        "weworkremotely": {"enabled": True},
        # The Muse API sits behind Cloudflare and answers 403/404 to plain HTTP clients.
        "themuse": {"enabled": False, "pages": 2},
        "himalayas": {"enabled": True, "count": 100},
        # Optional sources (the Dossier family), off until enabled.
        # freehire needs no key; adzuna needs app_id + app_key (free tier);
        # jsearch needs api_key (host: openwebninja or rapidapi).
        "freehire": {"enabled": False, "q": "", "cities": [], "limit": 50,
                     "posted_within_days": 30, "fetch_details": True},
        "adzuna": {"enabled": False, "app_id": "", "app_key": "", "was": [], "wo": "",
                   "umkreis": 30, "size": 50, "max_pages": 1, "veroeffentlichtseit": 30},
        "jsearch": {"enabled": False, "api_key": "", "host": "openwebninja", "query": "",
                    "location": "", "num_pages": 1, "country": "de", "date_posted": "month"},
    },
    "scan": {
        # Keep only postings whose title matches a profile role or skill term.
        "title_filter": True,
        # Hide/skip postings from staffing and recruiting agencies (heuristic).
        "exclude_agencies": False,
        "max_jobs_per_board": 200,
    },
    "tracker": {
        "followup_days": 7,
    },
    "documents": {
        # Default language for generated resume and cover letter: "de" or "en".
        "language": "de",
    },
    "drafts": {
        # Send immediately when a draft is approved (needs smtp.json in the data home).
        "auto_send_after_approve": False,
    },
}


def data_home(explicit: str | os.PathLike | None = None) -> Path:
    """Return the data home; ``JOB_SEARCH_HOME`` overrides the default."""
    raw = explicit if explicit is not None else os.environ.get(HOME_ENV)
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".hermes" / "job-search"


def profile_path(home: Path) -> Path:
    return home / "profile.md"


def config_path(home: Path) -> Path:
    return home / "config.json"


def db_path(home: Path) -> Path:
    return home / "state.db"


def documents_dir(home: Path) -> Path:
    return home / "documents"


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(home: Path) -> dict[str, Any]:
    """Defaults merged with ``config.json`` when present."""
    path = config_path(home)
    if not path.exists():
        return copy.deepcopy(DEFAULT_CONFIG)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"config.json is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("config.json must hold a JSON object")
    return _merge(DEFAULT_CONFIG, raw)


def read_raw_config(home: Path) -> dict[str, Any]:
    """The user's own ``config.json`` as written (defaults not merged in)."""
    path = config_path(home)
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"config.json is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("config.json must hold a JSON object")
    return raw


def write_raw_config(home: Path, raw: dict[str, Any]) -> Path:
    """Write ``config.json`` (0600) and keep a timestamped backup of the old file."""
    path = config_path(home)
    backups = home / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    if path.exists():
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        bak = backups / f"config-{stamp}.json"
        bak.write_bytes(path.read_bytes())
        bak.chmod(0o600)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def set_exclude_agencies(home: Path, enabled: bool) -> bool:
    """Toggle ``scan.exclude_agencies`` in local config.json (0600, with backup)."""
    raw = read_raw_config(home)
    scan = raw.get("scan")
    if not isinstance(scan, dict):
        scan = {}
    scan = dict(scan)
    scan["exclude_agencies"] = bool(enabled)
    raw["scan"] = scan
    write_raw_config(home, raw)
    return bool(scan["exclude_agencies"])


SOURCE_SECRET_FIELDS: dict[str, tuple[str, ...]] = {
    "adzuna": ("app_id", "app_key"),
    "jsearch": ("api_key",),
}
SOURCE_OPTION_FIELDS: dict[str, tuple[str, ...]] = {
    "jsearch": ("host",),
}
_JSEARCH_HOSTS = ("openwebninja", "rapidapi")


def source_credentials(home: Path) -> dict[str, Any]:
    """Which API key fields of the optional sources are filled (never the values)."""
    sources = load_config(home).get("sources") or {}
    out: dict[str, Any] = {}
    for name, fields in SOURCE_SECRET_FIELDS.items():
        section = sources.get(name) or {}
        entry: dict[str, Any] = {
            "enabled": bool(section.get("enabled")),
            **{key: bool(str(section.get(key) or "").strip()) for key in fields},
        }
        for option in SOURCE_OPTION_FIELDS.get(name, ()):
            entry[option] = str(section.get(option) or ("openwebninja" if option == "host" else ""))
        out[name] = entry
    return out


def set_source_credentials(home: Path, name: str, values: dict[str, Any]) -> dict[str, Any]:
    """Store API keys/options for one optional source in local config.json (0600).

    Empty strings clear a field. Returns only which fields are set, never values.
    """
    allowed = SOURCE_SECRET_FIELDS.get(name)
    if not allowed:
        raise ValueError(f"Quelle {name!r} hat keine API-Schlüssel")
    options = SOURCE_OPTION_FIELDS.get(name, ())
    unknown = sorted(set(values) - set(allowed) - set(options))
    if unknown:
        raise ValueError(f"unbekannte Felder für {name}: {', '.join(unknown)}")
    raw = read_raw_config(home)
    sources = raw.setdefault("sources", {})
    section = sources.get(name)
    if not isinstance(section, dict):
        section = {}
    else:
        section = dict(section)
    for key in allowed:
        if key in values:
            val = str(values[key] or "").strip()
            if len(val) > 500:
                raise ValueError(f"{key} ist zu lang")
            section[key] = val
    for key in options:
        if key in values:
            val = str(values[key] or "").strip()
            if key == "host" and val not in _JSEARCH_HOSTS:
                raise ValueError(f"host muss einer sein von: {', '.join(_JSEARCH_HOSTS)}")
            section[key] = val
    sources[name] = section
    write_raw_config(home, raw)
    return {
        key: bool(str(section.get(key) or "").strip())
        for key in (*allowed, *options)
    }


def set_source_enabled(home: Path, name: str, enabled: bool) -> dict[str, Any]:
    """Turn one aggregator (or arbeitsagentur) on/off in the user's config.json."""
    raw = read_raw_config(home)
    sources = raw.setdefault("sources", {})
    current = sources.get(name)
    if isinstance(current, dict):
        current = dict(current)
        current["enabled"] = bool(enabled)
    else:
        current = {"enabled": bool(enabled)}
    sources[name] = current
    write_raw_config(home, raw)
    return raw


def ensure_home(home: Path) -> None:
    """Create the data home and a default ``config.json`` (never overwrites)."""
    home.mkdir(parents=True, exist_ok=True)
    path = config_path(home)
    if not path.exists():
        path.write_text(
            json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
