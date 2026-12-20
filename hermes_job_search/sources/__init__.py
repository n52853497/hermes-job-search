"""Job source adapters.

Every source returns normalized job dicts::

    source, source_id, url, title, company, location, remote (bool|None),
    posted_at (YYYY-MM-DD or ""), salary (text), description (plain text)

All HTTP goes through an injectable ``fetch`` callable so tests never touch the
network. Only public, no-auth endpoints are used.

Families
--------
Company boards (need slugs/tokens in ``config.json``):
    greenhouse, ashby, lever, smartrecruiters, personio, recruitee
Aggregators (no config needed; ``enabled`` gates them):
    arbeitnow, remoteok, remotive, jobicy, weworkremotely, themuse, himalayas
Optional sources from the Dossier family (disabled by default; see config.json):
    freehire (keyless), adzuna (app_id/app_key), jsearch (api_key)
Regional API (opt-in, unofficial):
    arbeitsagentur
"""

from . import (  # noqa: F401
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

SOURCES = (
    "greenhouse", "ashby", "lever", "smartrecruiters", "personio", "recruitee",
    "arbeitsagentur", "arbeitnow", "remoteok", "remotive", "jobicy", "weworkremotely",
    "themuse", "himalayas", "freehire", "adzuna", "jsearch",
)

# Boards that take a list of company slugs/tokens.
BOARD_SOURCES = ("greenhouse", "ashby", "lever", "smartrecruiters", "personio", "recruitee")

# Sources without company slugs: one enabled flag each.
AGGREGATOR_SOURCES = ("arbeitnow", "remoteok", "remotive", "jobicy", "weworkremotely",
                      "themuse", "himalayas", "freehire", "adzuna", "jsearch")

__all__ = [
    "AGGREGATOR_SOURCES", "BOARD_SOURCES", "SOURCES", "adzuna", "arbeitsagentur", "arbeitnow",
    "ashby", "freehire", "greenhouse", "himalayas", "jobicy", "jsearch", "lever", "personio",
    "recruitee", "remoteok", "remotive", "smartrecruiters", "themuse", "weworkremotely",
]
