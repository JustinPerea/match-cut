# match-cut: report to Prime, 2026-12-02

The skill is built and committed to `main` in `~/Developer/tools/match-cut`. The repo has no remote and was not pushed. `~/.claude/skills/match-cut` is a symlink to `skills/match-cut/` in the repo.

## Commands and options

Run as `~/Developer/tools/match-cut/bin/match-cut <stage> <run-dir> [options]`. It runs Python `-I` from the repo's `.venv`.

| Stage | Does |
| --- | --- |
| `search` | Queries sources, applies the licence rule, downloads, removes duplicates |
| `detect` | Scores the shape in each image, writes `contact-sheet.jpg` |
| `render` | Aligns, encodes the MP4, writes `credits.json` and `credits.txt` |
| `verify` | Re-detects the shape in each cut of the decoded MP4, writes `frame-strip.jpg` and `verify.json`; exits 1 on a miss |
| `clean` | Deletes unused candidate downloads |
| `make` | All five in a row (skips `clean` if verify fails) |

Main options:
- search: `--shape circle|square`, `--query` (repeatable), `--queries`, `--per-query`, `--sources`
- detect: `--min-score` (0.85)
- render: `--aspect 16:9|1:1|9:16`, `--cuts` (12), `--duration` (5) or `--per-cut`, `--fps` (30), `--size` (0.7), `--drop`, `--only`, `--fill smear|border|blur`, `--min-coverage`, `--max-upscale`, `--roundtrip`, `--crf`, `--max-mb` (4)
- verify: `--tolerance` (0.025 of the target radius)

The full reference is in `skills/match-cut/SKILL.md`.

## Sources

Work now, no key: The Met, Art Institute of Chicago, Cleveland Museum of Art, Wikimedia Commons, Internet Archive.

- **Library of Congress:** the adapter works, but it yields nothing under the brief's rule. Most items say "No known restrictions on publication" or "Rights status not evaluated", and neither is a public-domain marking. Loosening that rule is Justin's call.
- **Smithsonian Open Access:** built. The parser was tested on a response recorded with api.data.gov's public `DEMO_KEY`. It needs a key for real use.
- **Europeana:** built. Its fixture is docs-derived because there is no key.
- **NYPL:** not built. Its API page says the Repo API is unavailable from 2026-08-01, with no replacement.
- **Rijksmuseum:** not built. The current API needs no key, contrary to the brief, but it takes several Linked Art requests per object to reach an image.

These are the keys to add. The names and variables are proposals; the code sends each key as an `X-Api-Key` header.

| Key name | Variable | Sign-up |
| --- | --- | --- |
| `match-cut/data-gov` | `DATA_GOV_API_KEY` | https://api.data.gov/signup/ (the Smithsonian docs also link https://edan.si.edu/openaccess/signup/form) |
| `match-cut/europeana` | `EUROPEANA_API_KEY` | https://pro.europeana.eu/pages/get-api (the page did not render for me) |

## Test results

- 56 unit tests pass with no network: the licence filter for every source, alignment maths for all three aspects, exact frame counts, detection round trip on synthetic images, recorded-fixture parsing for every source, the URL and peer-address checks, and key redaction.
- End-to-end at 16:9: circles, 5 s, 12 cuts, 150/150 frames, 1.38 MB, H.264. The images come from four distinct institutions, three each from AIC, the Met, Cleveland and Commons. Verify on frames decoded from the MP4 measured a worst offset of 1.7 px in centre or radius against a 252 px target radius. The flow was search, detect, render, then `--drop 27,41` and render again (one plate aligned to its inner well, one repeated medal), then verify and clean.
- 9:16 and 1:1 were each rendered once from a fresh search: 12 cuts each, worst offset 3.7 px at 9:16. These runs were deleted after checking.

## Paths

- MP4: `/Users/justinperea/Developer/tools/match-cut/examples/circles-16x9/match-cut.mp4`
- Contact sheet: `/Users/justinperea/Developer/tools/match-cut/examples/circles-16x9/contact-sheet.jpg`
- Credits: `/Users/justinperea/Developer/tools/match-cut/examples/circles-16x9/credits.json` and `credits.txt`
- Frame strip: `/Users/justinperea/Developer/tools/match-cut/examples/circles-16x9/frame-strip.jpg`

## Findings worth knowing

- **Commons licence:** `extmetadata.License` reports only one template. Two CC BY-SA 4.0 photos of 2023 Polish medals reported `pd` and got into the first example render. The rule now also rejects any hidden CC BY, CC BY-SA, GFDL or similar licence category.
- **The Met:** `/v1/search` was retired on 2026-10-01; the code uses `/v1.1`.
- **LoC rate limit:** my first probes went over LoC's 20 requests a minute and blocked this Mac for an hour. The adapter now waits 3.5 s between requests and stops on a 429.
- **Verify's blind spot:** verify and the render-time round-trip gate share one detector, so a pick aligned to the wrong circle every time (a plate's inner well) passes both. Contact-sheet review is the guard, and SKILL.md says so.

## Still untested

- LoC through the full pipeline, since no item has passed its licence rule.
- Smithsonian and Europeana through the full pipeline (no keys).
- Square shape: 1 of 35 real images passed, so it is marked experimental.
- A vision-model fallback, which was not built.
- The SKILL.md register pass was the declauding lint plus my own read, so it was not an independent review.
