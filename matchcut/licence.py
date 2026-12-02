"""The licence rule: keep an item only when the source's own rights field marks it
public domain or CC0. Each source has an exact allowlist of normalised values.
No substring matching, no guessing from prose."""

from __future__ import annotations

import re

PDM_URLS = {
    "creativecommons.org/publicdomain/mark/1.0",
}
CC0_URLS = {
    "creativecommons.org/publicdomain/zero/1.0",
}
PD_URLS = PDM_URLS | CC0_URLS


def norm_url(u: str | None) -> str:
    """http(s)://Creativecommons.org/publicdomain/zero/1.0/deed.en -> creativecommons.org/publicdomain/zero/1.0"""
    if not u:
        return ""
    u = u.strip().lower()
    u = re.sub(r"^https?://", "", u)
    u = re.sub(r"^www\.", "", u)
    u = re.sub(r"/deed\.[a-z-]+$", "", u)
    return u.rstrip("/")


def norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower()).rstrip(".")


# --- per-source rules -------------------------------------------------------

def met(obj: dict) -> tuple[bool, str]:
    ok = obj.get("isPublicDomain") is True
    return ok, "Public domain (The Met, isPublicDomain=true)" if ok else f"isPublicDomain={obj.get('isPublicDomain')!r}"


def aic(rec: dict) -> tuple[bool, str]:
    ok = rec.get("is_public_domain") is True
    return ok, "Public domain (Art Institute of Chicago, is_public_domain=true)" if ok else f"is_public_domain={rec.get('is_public_domain')!r}"


def cma(rec: dict) -> tuple[bool, str]:
    v = rec.get("share_license_status")
    ok = v == "CC0"
    return ok, "CC0 (Cleveland Museum of Art, share_license_status=CC0)" if ok else f"share_license_status={v!r}"


COMMONS_ALLOWED = {"pd", "cc0"}


# A Commons page can carry several licence templates, and extmetadata reports
# only one. A photo tagged {{self|cc-by-sa-4.0}} plus {{polishsymbol}} reports
# License=pd. Hidden licence categories list every template, so any of these
# vetoes the file.
COMMONS_VETO = re.compile(r"^Category:(CC[- ]BY|CC[- ]SA|GFDL|FAL\b|Free Art|GPL|LGPL|OGL|Copyrighted|Attribution)", re.I)


def commons(extmeta: dict, categories: list[str] | None = None) -> tuple[bool, str]:
    lic = norm((extmeta.get("License") or {}).get("value"))
    short = (extmeta.get("LicenseShortName") or {}).get("value") or lic
    if lic not in COMMONS_ALLOWED:
        return False, f"License={lic!r}"
    if norm((extmeta.get("AttributionRequired") or {}).get("value")) == "true":
        return False, "AttributionRequired=true"
    if categories is None:
        return False, "licence categories not fetched"
    veto = [c for c in categories if COMMONS_VETO.match(c)]
    if veto:
        return False, f"License={lic} but also {', '.join(veto)}"
    return True, f"{short} (Wikimedia Commons License={lic})"


def archive(doc: dict) -> tuple[bool, str]:
    raw = doc.get("licenseurl")
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    u = norm_url(raw)
    ok = u in PD_URLS
    label = "CC0 1.0" if u in CC0_URLS else "Public Domain Mark 1.0"
    return ok, f"{label} ({raw})" if ok else f"licenseurl={raw!r}"


# LoC: "No known restrictions on publication" is not a public-domain marking, so
# it does not pass. Only an explicit statement does.
LOC_ALLOWED = {"public domain", "no known restrictions on publication; public domain"}


def loc(item: dict) -> tuple[bool, str]:
    vals = [item.get("rights_advisory"), item.get("rights_information")]
    flat = []
    for v in vals:
        if isinstance(v, list):
            flat.extend(v)
        elif v:
            flat.append(v)
    for v in flat:
        if norm(v) in LOC_ALLOWED:
            return True, f"{v} (Library of Congress rights advisory)"
    return False, f"rights_advisory={flat!r}"


def smithsonian(content: dict) -> tuple[bool, str]:
    access = ((content.get("descriptiveNonRepeating") or {}).get("metadata_usage") or {}).get("access")
    ok = access == "CC0"
    return ok, "CC0 (Smithsonian Open Access, metadata_usage.access=CC0)" if ok else f"metadata_usage.access={access!r}"


def europeana(item: dict) -> tuple[bool, str]:
    rights = item.get("rights") or []
    if isinstance(rights, str):
        rights = [rights]
    for r in rights:
        if norm_url(r) in PD_URLS:
            return True, f"{r} (Europeana edm:rights)"
    return False, f"rights={rights!r}"
