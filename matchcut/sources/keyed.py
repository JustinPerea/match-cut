"""Sources that need a free API key. A source runs only when its environment
variable is set, which happens when the command is wrapped in
`~/.claude/scripts/with-key <name> -- ...`. The code never reads key files.

The Smithsonian fixture is a recorded response (public api.data.gov DEMO_KEY);
the Europeana one is docs-derived and labelled so."""

from __future__ import annotations

import os

from .. import licence
from ..http import Client
from .base import Candidate, first, strip_html

# --- Smithsonian Open Access (api.data.gov key) ----------------------------
# Docs: https://edan.si.edu/openaccess/apidocs/  Key: https://api.data.gov/signup/
SI = "https://api.si.edu/openaccess/api/v1.0/search"
SI_ENV = "DATA_GOV_API_KEY"


def smithsonian_parse_search(data: dict, query: str = "") -> list[Candidate]:
    out = []
    for row in (data.get("response") or {}).get("rows") or []:
        content = row.get("content") or {}
        ok, rights = licence.smithsonian(content)
        dnr = content.get("descriptiveNonRepeating") or {}
        media = [m for m in ((dnr.get("online_media") or {}).get("media") or [])
                 if m.get("type") == "Images" and ((m.get("usage") or {}).get("access") == "CC0")]
        if not ok or not media:
            continue
        ft = content.get("freetext") or {}
        out.append(Candidate(
            source="smithsonian", source_id=row.get("id") or "", title=strip_html(row.get("title")),
            creator="; ".join(strip_html(n.get("content")) for n in ft.get("name") or []),
            date="; ".join(strip_html(d.get("content")) for d in ft.get("date") or []),
            institution=f"Smithsonian Institution ({dnr.get('data_source') or row.get('unitCode') or ''})".replace(" ()", ""),
            source_url=dnr.get("record_link") or dnr.get("guid") or "", image_url=media[0].get("content") or "",
            rights=rights, query=query))
    return out


def smithsonian_search(client: Client, query: str, limit: int) -> list[Candidate]:
    data = client.get_json(SI, params={"q": f"{query} AND online_media_type:Images AND media_usage:CC0",
                                       "rows": limit * 2},
                           headers={"X-Api-Key": os.environ[SI_ENV]})  # api.data.gov accepts the key as a header
    return smithsonian_parse_search(data, query)[:limit]


# --- Europeana ------------------------------------------------------------
# Docs: https://europeana.atlassian.net/wiki/spaces/EF/pages/2385739812/Search+API+Documentation
# Key: https://pro.europeana.eu/pages/get-api
EU = "https://api.europeana.eu/record/v2/search.json"
EU_ENV = "EUROPEANA_API_KEY"


def europeana_parse_search(data: dict, query: str = "") -> list[Candidate]:
    out = []
    for it in data.get("items") or []:
        ok, rights = licence.europeana(it)
        img = first(it.get("edmIsShownBy"))
        if not ok or not img:
            continue
        out.append(Candidate(
            source="europeana", source_id=it.get("id") or "", title=strip_html(first(it.get("title"))),
            creator=strip_html(it.get("dcCreator")), date=strip_html(first(it.get("year"))),
            institution=strip_html(first(it.get("dataProvider"))) or "Europeana",
            source_url=it.get("guid") or "", image_url=img, rights=rights, query=query,
            extra={"host": "Europeana"}))
    return out


def europeana_search(client: Client, query: str, limit: int) -> list[Candidate]:
    data = client.get_json(EU, params={"query": query, "reusability": "open", "media": "true",
                                       "qf": "TYPE:IMAGE", "rows": limit * 3},
                           headers={"X-Api-Key": os.environ[EU_ENV]})  # header, so the key never sits in a URL
    return europeana_parse_search(data, query)[:limit]
