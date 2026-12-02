"""Parsing each source's results, from recorded fixtures (no network).
Recorded 2026-12-02 unless the fixture's _note says docs-derived."""

import json
from pathlib import Path

import pytest

from matchcut.sources import keyed, keyless

FX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FX / name).read_text())


def test_met_object_pd():
    c = keyless.met_parse_object(load("met_object.json"), "coin")
    assert c and c.source == "met" and c.source_id == "444866"
    assert c.image_url.startswith("https://images.metmuseum.org/")
    assert c.institution == "The Metropolitan Museum of Art"
    assert "Public domain" in c.rights and c.source_url


def test_met_object_not_pd_dropped():
    obj = load("met_object_not_pd.json")
    assert obj["isPublicDomain"] is False
    assert keyless.met_parse_object(obj) is None


def test_met_search_shape():
    d = load("met_search.json")
    assert isinstance(d["objectIDs"], list) and "total" in d


def test_aic_drops_non_pd():
    d = load("aic_search.json")
    flags = [r["is_public_domain"] for r in d["data"]]
    assert True in flags and False in flags  # the fixture holds both kinds
    out = keyless.aic_parse_search(d)
    assert len(out) == flags.count(True)
    assert all(c.image_url.endswith("/full/843,/0/default.jpg") for c in out)
    assert all(c.image_url.startswith(d["config"]["iiif_url"]) for c in out)


def test_cma_drops_copyrighted():
    d = load("cma_search.json")
    statuses = [r["share_license_status"] for r in d["data"]]
    assert "Copyrighted" in statuses
    out = keyless.cma_parse_search(d)
    assert len(out) == statuses.count("CC0")
    assert all(c.rights.startswith("CC0") for c in out)
    assert all(c.image_url.startswith("https://openaccess-cdn.clevelandart.org/") for c in out)


def test_commons_drops_cc_by_sa():
    d = load("commons_search.json")
    lic = [p["imageinfo"][0]["extmetadata"]["License"]["value"] for p in d["query"]["pages"].values()]
    assert any(x not in ("pd", "cc0") for x in lic)
    out = keyless.commons_parse_search(d)
    assert len(out) == sum(x in ("pd", "cc0") for x in lic)
    assert all("<" not in c.creator for c in out)  # HTML stripped
    assert all(c.image_url.startswith("https://") for c in out)
    assert all(c.institution.startswith("Wikimedia Commons") and "Own work" not in c.institution for c in out)


def test_archive_search_and_metadata():
    d = load("archive_search.json")
    docs = keyless.archive_parse_search(d)
    ids = [x["identifier"] for x in docs]
    assert "opencontext-10-coin-99-c-7-obverse" not in ids  # CC BY 4.0
    assert len(docs) == len(d["response"]["docs"]) - 1
    meta = load("archive_metadata.json")
    c = keyless.archive_parse_metadata(meta, {"identifier": meta["metadata"]["identifier"]})
    assert c and c.image_url.endswith(".jpg") and "_thumb" not in c.image_url
    assert c.rights.startswith("CC0")


def test_loc_parse_rejects_no_known_restrictions():
    item = {"item": {"id": "http://www.loc.gov/item/2016817976/", "title": "[Nantasket, side wheeler]",
                     "rights_advisory": "No known restrictions on publication.",
                     "image_url": ["https://tile.loc.gov/a_150px.jpg#h=110&w=150", "https://tile.loc.gov/av.jpg#h=753&w=1024"]}}
    assert keyless.loc_parse_item(item) is None
    item["item"]["rights_advisory"] = "Public domain."
    c = keyless.loc_parse_item(item)
    assert c and c.image_url == "https://tile.loc.gov/av.jpg" and c.source_id == "2016817976"


def test_loc_search_keeps_images_only():
    d = {"results": [{"id": "https://www.loc.gov/item/1/", "online_format": ["image"]},
                     {"id": "https://www.loc.gov/item/2/", "online_format": ["pdf"]}]}
    assert keyless.loc_parse_search(d) == ["https://www.loc.gov/item/1/"]


@pytest.mark.parametrize("name", ["smithsonian_search.json", "europeana_search.json"])
def test_keyed_fixtures_are_labelled(name):
    assert load(name)["_note"].startswith("DOCS-DERIVED")


def test_smithsonian_parse():
    out = keyed.smithsonian_parse_search(load("smithsonian_search.json"))
    assert [c.source_id for c in out] == ["edanmdm-nnm_1985.0441.0001"]
    assert out[0].institution.startswith("Smithsonian")


def test_europeana_parse():
    out = keyed.europeana_parse_search(load("europeana_search.json"))
    assert [c.source_id for c in out] == ["/2048128/item_1", "/2048128/item_2"]
