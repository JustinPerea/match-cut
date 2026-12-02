"""Sources that need no API key. Each has a pure parse_* function (tested against
recorded fixtures) and a search() that does the network calls."""

from __future__ import annotations

import re

from .. import licence
from ..http import Client, RateLimited
from .base import Candidate, first, strip_html

# --- The Met --------------------------------------------------------------
# Docs: https://metmuseum.github.io/  (v1/search retired 2026-10-01; v1.1 is paginated)
MET = "https://collectionapi.metmuseum.org/public/collection"


def met_parse_object(obj: dict, query: str = "") -> Candidate | None:
    ok, rights = licence.met(obj)
    img = obj.get("primaryImageSmall") or obj.get("primaryImage")
    if not ok or not img:
        return None
    return Candidate(
        source="met", source_id=str(obj["objectID"]), title=obj.get("title") or "",
        creator=obj.get("artistDisplayName") or obj.get("culture") or "",
        date=obj.get("objectDate") or "", institution="The Metropolitan Museum of Art",
        source_url=obj.get("objectURL") or f"https://www.metmuseum.org/art/collection/search/{obj['objectID']}",
        image_url=img, rights=rights, query=query,
        extra={"image_url_large": obj.get("primaryImage")} if obj.get("primaryImage") not in (None, "", img) else {})


def met_search(client: Client, query: str, limit: int) -> list[Candidate]:
    data = client.get_json(f"{MET}/v1.1/search", params={"q": query, "hasImages": "true", "limit": min(500, limit * 4)})
    out = []
    for oid in data.get("objectIDs") or []:
        if len(out) >= limit:
            break
        try:
            obj = client.get_json(f"{MET}/v1/objects/{oid}")
        except RateLimited:
            raise
        except Exception:
            continue
        c = met_parse_object(obj, query)
        if c:
            out.append(c)
    return out


# --- Art Institute of Chicago --------------------------------------------
# Docs: https://api.artic.edu/docs/  (60 req/min anonymous; IIIF /full/843,/0/default.jpg)
AIC = "https://api.artic.edu/api/v1/artworks/search"
AIC_FIELDS = "id,title,image_id,is_public_domain,artist_display,date_display"


def aic_parse_search(data: dict, query: str = "") -> list[Candidate]:
    iiif = (data.get("config") or {}).get("iiif_url") or "https://www.artic.edu/iiif/2"
    out = []
    for r in data.get("data") or []:
        ok, rights = licence.aic(r)
        if not ok or not r.get("image_id"):
            continue
        out.append(Candidate(
            source="aic", source_id=str(r["id"]), title=r.get("title") or "",
            creator=strip_html(r.get("artist_display")), date=r.get("date_display") or "",
            institution="Art Institute of Chicago",
            source_url=f"https://www.artic.edu/artworks/{r['id']}",
            image_url=f"{iiif}/{r['image_id']}/full/843,/0/default.jpg", rights=rights, query=query,
            # AIC asks for 843 px on bulk downloads; the larger size is fetched
            # only for a picked image that would otherwise need upscaling.
            extra={"image_url_large": f"{iiif}/{r['image_id']}/full/1686,/0/default.jpg"}))
    return out


def aic_search(client: Client, query: str, limit: int) -> list[Candidate]:
    ua = client.s.headers["User-Agent"]
    data = client.get_json(AIC, params={"q": query, "limit": min(100, limit * 2), "fields": AIC_FIELDS,
                                        "query[term][is_public_domain]": "true"},
                           headers={"AIC-User-Agent": ua})
    return aic_parse_search(data, query)[:limit]


# --- Cleveland Museum of Art ---------------------------------------------
# Docs: https://openaccess-api.clevelandart.org/
CMA = "https://openaccess-api.clevelandart.org/api/artworks/"


def cma_parse_search(data: dict, query: str = "") -> list[Candidate]:
    out = []
    for r in data.get("data") or []:
        ok, rights = licence.cma(r)
        web = ((r.get("images") or {}).get("web") or {}).get("url")
        large = ((r.get("images") or {}).get("print") or {}).get("url")
        if not ok or not web:
            continue
        creators = "; ".join(c.get("description") or "" for c in (r.get("creators") or []) if c.get("description"))
        out.append(Candidate(
            source="cma", source_id=str(r["id"]), title=r.get("title") or "",
            creator=creators or strip_html(first(r.get("culture"))),
            date=r.get("creation_date") or "", institution="Cleveland Museum of Art",
            source_url=r.get("url") or "", image_url=web, rights=rights, query=query,
            extra={"image_url_large": large} if large else {}))
    return out


def cma_search(client: Client, query: str, limit: int) -> list[Candidate]:
    data = client.get_json(CMA, params={"q": query, "cc0": 1, "has_image": 1, "limit": limit * 2})
    return cma_parse_search(data, query)[:limit]


# --- Wikimedia Commons ----------------------------------------------------
# Docs: https://www.mediawiki.org/wiki/API:Search , https://www.mediawiki.org/wiki/API:Imageinfo
COMMONS = "https://commons.wikimedia.org/w/api.php"


def commons_parse_search(data: dict, query: str = "") -> list[Candidate]:
    pages = sorted(((data.get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        ii = first(p.get("imageinfo"), {}) or {}
        em = ii.get("extmetadata") or {}
        cats = [c["title"] for c in p["categories"]] if "categories" in p else None
        ok, rights = licence.commons(em, cats)
        img = ii.get("thumburl") or ii.get("url")
        if not ok or not img:
            continue
        title = strip_html((em.get("ObjectName") or {}).get("value")) or p["title"].removeprefix("File:")
        credit = strip_html((em.get("Credit") or {}).get("value"))
        inst = "Wikimedia Commons" + (f" (credit: {credit})" if credit and credit.lower() != "own work" else "")
        out.append(Candidate(
            source="commons", source_id=str(p["pageid"]), title=title,
            creator=strip_html((em.get("Artist") or {}).get("value")),
            date=strip_html((em.get("DateTimeOriginal") or {}).get("value")),
            institution=inst,
            source_url=ii.get("descriptionurl") or "", image_url=img, rights=rights, query=query,
            extra={"host": "Wikimedia Commons"}))
    return out


def commons_search(client: Client, query: str, limit: int) -> list[Candidate]:
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": min(50, limit * 2),
        "prop": "imageinfo|categories", "iiprop": "url|extmetadata|size", "iiurlwidth": 1600,
        "iiextmetadatafilter": "LicenseShortName|License|UsageTerms|AttributionRequired|Artist|DateTimeOriginal|ObjectName|Credit",
        "clshow": "hidden", "cllimit": "max"}
    data = client.get_json(COMMONS, params=params)
    pages = data["query"]["pages"]
    # Categories can run past one response; follow `continue` (same search, so
    # the generator is pinned) until every page's categories are in.
    for _ in range(10):
        cont = data.get("continue")
        if not cont or "clcontinue" not in cont:
            break
        data = client.get_json(COMMONS, params={**params, **cont})
        for pid, pg in (data.get("query") or {}).get("pages", {}).items():
            if "categories" in pg and pid in pages:
                pages[pid].setdefault("categories", []).extend(pg["categories"])
    else:
        if "clcontinue" in (data.get("continue") or {}):
            # Paging did not finish: some category lists are partial. Fail closed.
            for pg in pages.values():
                pg.pop("categories", None)
    return commons_parse_search({"query": {"pages": pages}}, query)[:limit]


# --- Internet Archive -----------------------------------------------------
# Docs: https://archive.org/advancedsearch.php , https://archive.org/developers/metadata.html
IA_SEARCH = "https://archive.org/advancedsearch.php"


def archive_parse_search(data: dict) -> list[dict]:
    """Search hits that pass the licence rule (image URL comes from the metadata call)."""
    return [d for d in (data.get("response") or {}).get("docs") or [] if licence.archive(d)[0]]


def archive_parse_metadata(meta: dict, doc: dict, query: str = "") -> Candidate | None:
    md = meta.get("metadata") or {}
    ok, rights = licence.archive(md if md.get("licenseurl") else doc)
    if not ok:
        return None
    files = [f for f in meta.get("files") or []
             if f.get("format") in ("JPEG", "PNG") and not f["name"].startswith("__ia_thumb")
             and "_thumb" not in f["name"]]
    files = [f for f in files if int(f.get("size") or 0) < 25_000_000]
    if not files:
        return None
    best = max(files, key=lambda f: int(f.get("size") or 0))
    ident = md.get("identifier") or doc["identifier"]
    contributor = strip_html(md.get("contributor")) or strip_html(md.get("source"))
    return Candidate(
        source="archive", source_id=ident, title=strip_html(md.get("title") or doc.get("title")),
        creator=strip_html(md.get("creator") or doc.get("creator")), date=strip_html(md.get("date") or doc.get("date")),
        institution=contributor or "Internet Archive",
        source_url=f"https://archive.org/details/{ident}",
        image_url=f"https://archive.org/download/{ident}/{best['name']}", rights=rights, query=query,
        extra={"host": "Internet Archive"})


def archive_search(client: Client, query: str, limit: int) -> list[Candidate]:
    lic = " OR ".join(f'licenseurl:"{s}://creativecommons.org/publicdomain/{k}/1.0/"'
                      for s in ("http", "https") for k in ("zero", "mark"))
    q = f"({query}) AND mediatype:image AND ({lic})"
    data = client.get_json(IA_SEARCH, params={
        "q": q, "fl[]": ["identifier", "title", "creator", "date", "licenseurl"],
        "rows": limit * 2, "output": "json"})
    out = []
    for doc in archive_parse_search(data):
        if len(out) >= limit:
            break
        try:
            meta = client.get_json(f"https://archive.org/metadata/{doc['identifier']}")
        except RateLimited:
            raise
        except Exception:
            continue
        c = archive_parse_metadata(meta, doc, query)
        if c:
            out.append(c)
    return out


# --- Library of Congress --------------------------------------------------
# Docs: https://www.loc.gov/apis/json-and-yaml/ ; limits:
# https://www.loc.gov/apis/json-and-yaml/working-within-limits/ (20 req/min, 1 h block)
LOC = "https://www.loc.gov/photos/"
LOC_MAX_ITEMS = 10  # item lookups per query; each costs one of the 20 requests a minute


def loc_parse_search(data: dict) -> list[str]:
    return [r["id"] for r in data.get("results") or [] if r.get("id") and "image" in (r.get("online_format") or [])]


def loc_parse_item(data: dict, query: str = "") -> Candidate | None:
    item = data.get("item") or {}
    ok, rights = licence.loc(item)
    if not ok:
        return None
    imgs = [u for u in (item.get("image_url") or []) if u]
    if not imgs:
        return None
    def width(u):  # URLs carry their size as a #h=..&w=.. fragment
        m = re.search(r"[#&]w=(\d+)", u)
        return int(m.group(1)) if m else 0
    img = max(imgs, key=width).split("#")[0]
    return Candidate(
        source="loc", source_id=str(item.get("id") or data.get("id") or img).rstrip("/").split("/")[-1],
        title=strip_html(item.get("title")), creator=strip_html(item.get("contributor_names") or item.get("contributors")),
        date=strip_html(item.get("date")), institution="Library of Congress",
        source_url=str(item.get("id") or ""), image_url=img, rights=rights, query=query)


def loc_search(client: Client, query: str, limit: int) -> list[Candidate]:
    data = client.get_json(LOC, params={"q": query, "fo": "json", "c": 25, "at": "results"})
    out = []
    for url in loc_parse_search(data)[:LOC_MAX_ITEMS]:
        if len(out) >= limit:
            break
        # Search ids are http://; asking for https saves a redirect, and each
        # request counts against LoC's 20 a minute.
        url = "https://" + url.split("://", 1)[-1].lstrip("/")
        item = client.get_json(url, params={"fo": "json", "at": "item"})
        c = loc_parse_item(item, query)
        if c:
            out.append(c)
    return out
