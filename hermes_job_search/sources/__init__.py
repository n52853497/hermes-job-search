"""Job source adapters.

Every source returns normalized job dicts::

    source, source_id, url, title, company, location, remote (bool|None),
    posted_at (YYYY-MM-DD or ""), salary (text), description (plain text)

All HTTP goes through an injectable ``fetch(url, headers=...) -> dict`` so tests
never touch the network. Only public, no-auth endpoints are used.
"""

from . import arbeitsagentur, ashby, greenhouse, lever  # noqa: F401

SOURCES = ("greenhouse", "ashby", "lever", "arbeitsagentur")

__all__ = ["SOURCES", "arbeitsagentur", "ashby", "greenhouse", "lever"]
