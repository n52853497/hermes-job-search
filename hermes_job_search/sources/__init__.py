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
Regional API (opt-in, unofficial):
    arbeitsagentur
"""

from . import (  # noqa: F401
    arbeitnow,
    arbeitsagentur,
    ashby,
    greenhouse,
    himalayas,
    jobicy,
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
    "themuse", "himalayas",
)

# Boards that take a list of company slugs/tokens.
BOARD_SOURCES = ("greenhouse", "ashby", "lever", "smartrecruiters", "personio", "recruitee")

# Sources without company slugs: one enabled flag each.
AGGREGATOR_SOURCES = ("arbeitnow", "remoteok", "remotive", "jobicy", "weworkremotely",
                      "themuse", "himalayas")

__all__ = [
    "AGGREGATOR_SOURCES", "BOARD_SOURCES", "SOURCES", "arbeitsagentur", "arbeitnow", "ashby",
    "greenhouse", "himalayas", "jobicy", "lever", "personio", "recruitee", "remoteok",
    "remotive", "smartrecruiters", "themuse", "weworkremotely",
]
