from matchcut import licence


def test_met():
    assert licence.met({"isPublicDomain": True})[0]
    assert not licence.met({"isPublicDomain": False})[0]
    assert not licence.met({"isPublicDomain": "true"})[0]  # exact boolean only
    assert not licence.met({})[0]


def test_aic():
    assert licence.aic({"is_public_domain": True})[0]
    assert not licence.aic({"is_public_domain": False})[0]


def test_cma():
    assert licence.cma({"share_license_status": "CC0"})[0]
    for v in ("Copyrighted", "Other", None, "cc0 "):
        assert not licence.cma({"share_license_status": v})[0]


def test_commons():
    em = lambda v: {"License": {"value": v}, "LicenseShortName": {"value": v}}
    assert licence.commons(em("pd"), ["Category:PD-anon-expired"])[0]
    assert licence.commons(em("cc0"), ["Category:CC-Zero"])[0]
    for v in ("cc-by-sa-4.0", "cc-by-4.0", "", "fal"):
        assert not licence.commons(em(v), [])[0]
    # pd from one template, CC BY-SA from another: rejected
    assert not licence.commons(em("pd"), ["Category:CC-BY-SA-4.0", "Category:PD Polish Symbol"])[0]
    assert not licence.commons(em("pd"), ["Category:GFDL"])[0]
    # categories not fetched: rejected, never assumed clean
    assert not licence.commons(em("pd"), None)[0]
    e = em("pd") | {"AttributionRequired": {"value": "true"}}
    assert not licence.commons(e, [])[0]


def test_archive_urls():
    ok = ["https://creativecommons.org/publicdomain/zero/1.0/", "http://creativecommons.org/publicdomain/mark/1.0",
          "https://creativecommons.org/publicdomain/zero/1.0/deed.en"]
    bad = ["http://creativecommons.org/licenses/by/4.0/", "https://creativecommons.org/licenses/by-nc/3.0/",
           "https://example.org/publicdomain/zero/1.0/", "", None]
    for u in ok:
        assert licence.archive({"licenseurl": u})[0], u
    for u in bad:
        assert not licence.archive({"licenseurl": u})[0], u


def test_loc_strict():
    assert not licence.loc({"rights_advisory": "No known restrictions on publication."})[0]
    assert not licence.loc({"rights_advisory": "Rights status not evaluated."})[0]
    assert not licence.loc({"rights_advisory": "Many items are in the public domain or have no known restrictions"})[0]
    assert licence.loc({"rights_advisory": "Public domain"})[0]


def test_smithsonian():
    c = lambda a: {"descriptiveNonRepeating": {"metadata_usage": {"access": a}}}
    assert licence.smithsonian(c("CC0"))[0]
    assert not licence.smithsonian(c("Usage conditions apply"))[0]


def test_europeana():
    assert licence.europeana({"rights": ["http://creativecommons.org/publicdomain/mark/1.0/"]})[0]
    assert not licence.europeana({"rights": ["http://creativecommons.org/licenses/by-sa/4.0/"]})[0]
    assert not licence.europeana({"rights": ["http://rightsstatements.org/vocab/NoC-NC/1.0/"]})[0]
