"""Source registry."""

from __future__ import annotations

import os

from . import keyed, keyless

# name -> (search function, env var needed or None, key name for with-key)
SOURCES = {
    "met": (keyless.met_search, None, None),
    "aic": (keyless.aic_search, None, None),
    "cma": (keyless.cma_search, None, None),
    "commons": (keyless.commons_search, None, None),
    "archive": (keyless.archive_search, None, None),
    "loc": (keyless.loc_search, None, None),
    "smithsonian": (keyed.smithsonian_search, keyed.SI_ENV, "match-cut/data-gov"),
    "europeana": (keyed.europeana_search, keyed.EU_ENV, "match-cut/europeana"),
}

DEFAULT_SOURCES = ["met", "aic", "cma", "commons", "archive", "loc", "smithsonian", "europeana"]


def available(names: list[str]) -> tuple[list[str], list[str]]:
    """Split requested sources into runnable ones and skipped keyed ones."""
    run, skipped = [], []
    for n in names:
        if n not in SOURCES:
            raise SystemExit(f"unknown source {n!r}; known: {', '.join(SOURCES)}")
        env = SOURCES[n][1]
        if env and not os.environ.get(env):
            skipped.append(n)
        else:
            run.append(n)
    return run, skipped
