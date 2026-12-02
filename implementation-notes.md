# Implementation notes

Built 2026-12-02 from `BRIEF.md`.

## API docs read, and what they changed

| Source | Docs | What mattered |
| --- | --- | --- |
| The Met | https://metmuseum.github.io/ | `/v1/search` was retired on 2026-10-01 (a live call returns a retirement message). The code uses `/v1.1/search` (`offset`/`limit`, max 500, offset+limit ≤ 10,000), then `/v1/objects/{id}`. Limit: 80 requests/s. Licence field: `isPublicDomain`. |
| Art Institute of Chicago | https://api.artic.edu/docs/ | 60 requests/min anonymous. Filter `query[term][is_public_domain]=true`. Images through IIIF at `/full/843,/0/default.jpg` as recommended. Asks for an `AIC-User-Agent` header. Its image server returned 403 to a User-Agent containing `python-requests`, so the UA has no library token. |
| Cleveland Museum of Art | https://openaccess-api.clevelandart.org/ | `share_license_status` is `CC0`, `Copyrighted` or `Other`; only `CC0` items have CC0 images. `cc0=1&has_image=1`. |
| Wikimedia Commons | https://www.mediawiki.org/wiki/API:Search, https://www.mediawiki.org/wiki/API:Imageinfo, https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy | `extmetadata.License` is a normalised code (`pd`, `cc0`, `cc-by-sa-4.0`, …), so the allowlist is exact. The thumbnail URL comes from `thumburl` (asking for 1600 px returned a different bucket, so never build it). The UA policy asks for contact details; the brief forbids personal ones, so contact is opt-in through `MATCH_CUT_CONTACT`. |
| Internet Archive | https://archive.org/advancedsearch.php, https://archive.org/developers/metadata.html | Wildcards with `/` in `licenseurl:` broke the Elasticsearch backend; the query uses exact quoted URLs for CC0 and PDM, http and https. Many hits are mirrors of Cleveland items (`clevelandart-*`). |
| Library of Congress | https://www.loc.gov/apis/json-and-yaml/, https://www.loc.gov/apis/json-and-yaml/working-within-limits/ | 20 requests/min, with a one-hour block when exceeded. Search results carry no rights field, so each item costs a second request. Most photos say "No known restrictions on publication", which is not a public-domain marking. |
| Smithsonian Open Access | https://edan.si.edu/openaccess/apidocs/ | Key from api.data.gov. `content.descriptiveNonRepeating.metadata_usage.access == "CC0"`. |
| Europeana | https://europeana.atlassian.net/wiki/spaces/EF/pages/2385739812/Search+API+Documentation | `reusability=open` includes CC BY, so each item's `rights` URL is checked against CC0 and PDM. |
| NYPL | https://api.repo.nypl.org/ | Not built. The page says the Repo API is deprecated and unavailable from 2026-08-01, with no replacement planned. The endpoint still answered 401 without a token on 2026-12-02. |
| Rijksmuseum | https://data.rijksmuseum.nl/docs/ | Not built. The brief lists it as keyed, but the current Search API answered without a key on 2026-12-02. It returns Linked Art, which takes several requests per object to reach an image, so it was left for later. |

## Decisions not in the brief

- **Stages with a manifest.** `search → detect → render → verify`, with state in
  `candidates.json`, so the contact sheet review happens between detect and render.
  `make` runs all four.
- **One score.** Detection score = min(fill, circularity, axis ratio, edge support)
  for contours; min(edge support, ring contrast) for Hough. Edge support counts
  edges within ±4% of the radius at 180 angles, from gray Canny (Otsu thresholds)
  plus Canny on Lab a/b, so gold-on-grey coins register.
- **Sub-pixel refit.** Each circle is refit by least squares to nearby edge pixels.
  Before this, a Hough-path medal landed 6.4 px off target; after it, the worst cut
  in the example is 1.5 px.
- **Round-trip gate in render.** Each aligned frame is detected again and rejected
  if centre or size is off by more than 1.6% of the target radius. Before the
  least-squares refit it caught a plate's inner well (85 px off), an oblique coin
  (17 px) and coin pairs. After the refit, one inner-well plate (#27) passed both
  the gate and verify, because the detector finds the same wrong circle every
  time. Only the contact sheet showed it. The gate and verify share one detector,
  so neither can catch a stable wrong detection.
- **Tolerances are relative.** Verify allows 2.5% of the target radius. A fixed
  6 px failed a well-centred 1:1 medal whose drop shadow merges with its rim
  (8.1 px on a 378 px radius).
- **Fill.** The default `smear` replicates the photo border and blurs it, and the
  photo edge fades over 4% of the short side. A flat median colour (`border`) left
  visible panels on gradient backdrops.
- **Exact frame counts.** Raw frames go to ffmpeg over a pipe, with integer frames
  per cut that sum to fps × duration. This avoids the concat demuxer's
  last-image duration problem.
- **Duplicates.** Correlation of 32×32 grey thumbnails ≥ 0.97. A 16×16 average hash
  merged different coins on the same black backdrop.
- **Commons licence.** `extmetadata.License` reports one template. Three 2023
  Polish medal photos reported `pd` (from `{{polishsymbol}}`) while the page also
  had `{{self|cc-by-sa-4.0}}`. Two of them were in the first example render. The
  rule now also rejects any hidden licence category for CC BY, CC BY-SA, GFDL,
  FAL, GPL or OGL, and rejects a file when its categories were not fetched.
- **Large images on demand.** Search fetches web sizes (AIC asks for 843 px on
  bulk downloads). Render fetches the larger image only for a candidate that would
  otherwise need more than 2x upscaling. 9:16 went from 5 usable cuts to 12.
- **Network safety.** Image URLs come from third-party metadata. Every request and
  redirect hop must be https to a publicly routable address. Keys go in an
  `X-Api-Key` header (api.data.gov's developer manual documents it; Europeana
  answered "API key is invalid" to a header-only request, so it reads the header).
  Logged errors are redacted.
- **Licence allowlists** are exact per source (`matchcut/licence.py`). LoC accepts
  only an explicit "Public domain" advisory, so it yields close to nothing.
  Loosening that is Justin's call.
- **Coverage and upscale.** Images that would cover under 55% of the frame or need
  more than 2× enlargement are skipped.

## Surprises

- My first LoC probes (about 28 requests in a minute, before reading the limits
  page) got this Mac blocked for an hour (HTTP 429). The adapter now waits 3.5 s
  between requests and stops a source on its first 429 or CAPTCHA page.
- Hough on plates prefers the inner well. The contour path picks the rim once edge
  support is measured properly, and the round-trip gate catches the rest.

## Not done or not tested

- LoC: after the block lifted (18:46), three requests were recorded as fixtures:
  one search and one item (a second item request returned nothing). The item says
  "Rights status not evaluated", so it is dropped. The parser now picks the widest
  image by its `#w=` fragment; the item-level list held only a 150 px thumbnail.
  No LoC item has passed the licence rule in any test, and LoC has not run through
  the full pipeline.
- Smithsonian: parser tested on a response recorded with api.data.gov's public
  `DEMO_KEY`; never run through the full pipeline.
- Europeana: no key, so its fixture is docs-derived and labelled that way.
- Square shape: unit-tested on synthetic images. On real images (queries tile and
  quilt; Met, AIC, CMA) 1 of 35 passed, so it cannot make a video yet. Tiles and
  quilts are mostly photographed edge to edge or are rectangles.
- 1:1 and 9:16 were rendered and verified once each (12 cuts, worst 3.7 px at 9:16),
  but only the 16:9 example is kept.
- A vision-model fallback is not built.
