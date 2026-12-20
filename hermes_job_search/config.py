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
    },
    "scan": {
        # Keep only postings whose title matches a profile role or skill term.
        "title_filter": True,
        "max_jobs_per_board": 200,
    },
    "tracker": {
        "followup_days": 7,
    },
    "documents": {
        # Default language for generated resume and cover letter: "de" or "en".
        "language": "de",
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


def ensure_home(home: Path) -> None:
    """Create the data home and a default ``config.json`` (never overwrites)."""
    home.mkdir(parents=True, exist_ok=True)
    path = config_path(home)
    if not path.exists():
        path.write_text(
            json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
