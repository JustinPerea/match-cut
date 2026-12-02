---
name: match-cut
description: Make a short match-cut video (hard cuts between many different objects that share one shape, each placed at the same spot and size in the frame) from public-domain and CC0 museum images. Use when someone asks for a match cut, a "same shape, different object" montage, or a fast cut sequence of circles (coins, medals, plates, mirrors), or squares, built from free collections such as The Met, the Art Institute of Chicago, the Cleveland Museum of Art, Wikimedia Commons or the Internet Archive. It searches the collections, keeps only items each source marks public domain or CC0, finds the shape with OpenCV, aligns every image to it, renders an H.264 MP4 and writes credits files.
---

# match-cut

The skill turns a shape (circle or square) into a 5-second hard-cut video. Every
cut shows a different public-domain object, with the shape at the same centre and
size. The code lives in `~/Developer/tools/match-cut` and runs in its own venv.

## Command

```bash
~/Developer/tools/match-cut/bin/match-cut <stage> <run-dir> [options]
```

`bin/match-cut` runs Python with `-I` (isolated mode), because the run directory
holds downloaded images, which are untrusted data. Put run directories somewhere
durable, such as a project's `assets/` folder or `~/Developer/tools/match-cut/runs/`
(gitignored). Don't use a scratchpad: the video and credits should outlive the
session.

## Stages

| Stage | What it does | Writes |
| --- | --- | --- |
| `search` | Queries each source, keeps items whose own rights field says public domain or CC0, downloads them and drops duplicates | `downloads/`, `candidates.json` |
| `detect` | Finds the shape in each image and scores it 0 to 1 | `contact-sheet.jpg`, scores in `candidates.json` |
| `render` | Aligns the chosen images and encodes the MP4. Run it again with `--drop` as often as needed | `match-cut.mp4`, `credits.json`, `credits.txt` |
| `verify` | Re-detects the shape in the middle frame of each cut of the encoded MP4 and measures its offset from the target | `frame-strip.jpg`, `verify.json` |
| `clean` | Deletes the candidate downloads the last render did not use, keeping the video's own images for a re-render | |
| `make` | search, detect, render, verify and clean in a row, with no review stop | all of the above |

The usual flow for work someone will see:

1. `match-cut search runs/coins --shape circle`
2. `match-cut detect runs/coins`, then look at `contact-sheet.jpg`. Each tile shows
   `#<number> <source> <score>` and the detected outline, green when it passed the
   bar and red when it failed. Note the numbers of any bad picks.
3. `match-cut render runs/coins --drop 12,31`
4. `match-cut verify runs/coins`, then look at `frame-strip.jpg`. The red ring is the
   target; each object should fill it exactly. The command exits 1 if a cut is
   more than `--tolerance` px off.
5. `match-cut clean runs/coins` once the picks are final.

Use `make` when nobody needs to review the picks.

## Options

`search`
- `--shape circle|square` (default circle). Squares are experimental: on a
  2026-12-02 test (queries tile and quilt, Met, AIC and CMA) 1 of 35 images
  passed, too few for a video. Use circles for real work.
- `--query TERM`, repeatable. Without it, the shape's preset list is used: for
  circles that is coin, medal, plate, dish, mirror, medallion, clock, wheel.
- `--queries N`: how many preset queries to use (default 3)
- `--per-query N`: items per source per query (default 6)
- `--sources met,aic,cma,commons,archive,loc,smithsonian,europeana` (default all;
  keyed sources without a key are skipped with a message)

`detect`
- `--min-score F`: the confidence bar (default 0.85). The score is the lowest of
  the shape terms (fill, circularity, axis ratio) and edge support, which is the
  share of the fitted outline that lies on an image edge. The terms are recorded
  per image in `candidates.json`.

`render`
- `--aspect 16:9|1:1|9:16`: 1280x720, 1080x1080 or 1080x1920 (default 16:9)
- `--cuts N` (default 12). `--duration S` sets the total length (default 5);
  `--per-cut S` sets each cut's length instead. Frames are split as integers that
  add up exactly to fps x duration.
- `--fps N` (default 30)
- `--size F`: the shape's diameter or side as a fraction of the frame's short side
  (default 0.7)
- `--drop 3,7`: leave out these contact-sheet numbers. `--only 4,9,2`: use exactly
  these, in this order; the score bar and round-trip check are skipped.
- `--fill smear|border|blur`: what fills the frame where the source image doesn't
  reach. `smear` (default) replicates the photo's border and blurs it; `border`
  uses the backdrop's median colour; `blur` uses a blurred copy of the whole image.
- `--min-coverage F` (default 0.55) and `--max-upscale F` (default 2.0) reject
  images that would leave most of the frame empty or need enlarging too far.
- `--roundtrip PX` (default 4): renders each aligned frame, detects the shape
  again, and skips the image if it is more than PX off. This catches a detector
  that locked onto the wrong circle (a plate's inner well, one coin of a pair, a
  coin shot at an angle). `--roundtrip 0` turns it off.
- `--crf N` (default 22) and `--max-mb F` (default 4): if the MP4 is over the size
  limit, it is re-encoded at crf+3 until it fits.

`verify`
- `--tolerance PX` (default 6)

The video has no text, captions or panels. Credits are only in the files.

## Licence rule

An item is kept only when the source's own rights field marks it public domain or
CC0, matched against an exact allowlist per source in `matchcut/licence.py`:

| Source | Field | Accepted |
| --- | --- | --- |
| The Met | `isPublicDomain` | `true` |
| Art Institute of Chicago | `is_public_domain` | `true` |
| Cleveland Museum of Art | `share_license_status` | `CC0` |
| Wikimedia Commons | `extmetadata.License` | `pd`, `cc0` |
| Internet Archive | `licenseurl` | CC0 1.0 or Public Domain Mark 1.0 URLs |
| Library of Congress | `rights_advisory` | an explicit "Public domain" only |
| Smithsonian | `metadata_usage.access` | `CC0` |
| Europeana | `rights` | CC0 1.0 or Public Domain Mark 1.0 URLs |

The Library of Congress marks most photos "No known restrictions on publication".
That is not a public-domain statement, so those items are dropped and LoC yields
few or no images. Only Justin can decide to loosen this rule.

`credits.json` records, for every image used: title, creator, date, institution,
source page URL, image URL, rights statement, and the cut's start time and length.
`credits.txt` is the same list as plain text.

## Keyed sources

Smithsonian Open Access and Europeana need a free key. The code never reads key
files; it reads the key from an environment variable, which
`~/.claude/scripts/with-key` sets:

| Source | Key name in `keys list` | Variable | Sign-up |
| --- | --- | --- | --- |
| Smithsonian | `match-cut/data-gov` | `DATA_GOV_API_KEY` | https://api.data.gov/signup/ |
| Europeana | `match-cut/europeana` | `EUROPEANA_API_KEY` | https://pro.europeana.eu/pages/get-api |

Check which keys exist with `~/.claude/scripts/keys list`, then wrap the command
once for each key you have:

```bash
~/.claude/scripts/with-key match-cut/data-gov -- \
  ~/.claude/scripts/with-key match-cut/europeana -- \
  ~/Developer/tools/match-cut/bin/match-cut search runs/coins
```

Signing up for keys and adding them is Justin's job; never create an account or a
key. To add a new keyed source, write a `<name>_parse_search` and `<name>_search`
in `matchcut/sources/keyed.py`, add a rule to `licence.py`, register the source in
`matchcut/sources/__init__.py`, and add a fixture and tests.

## Rate limits and identity

Every request carries the User-Agent `match-cut/0.1.0 (public-domain image search
tool)`, with no personal details. Wikimedia and the Art Institute of Chicago ask
for contact details in it; set `MATCH_CUT_CONTACT` to a project URL or a shared
mailbox to add one. Requests are spaced per host from each API's published limit
(`matchcut/http.py`). LoC allows 20 requests a minute and blocks for an hour if
that is exceeded, so it is spaced at 3.5 s, and a 429 or CAPTCHA page from any
source stops that source for the run.

## Cost

Local OpenCV only; no paid API or vision model. A vision-model check could rescue
images the detector scores low, but it is not built.

## Files

- `ARCHITECTURE.md`: how the parts connect and the traps
- `implementation-notes.md`: API docs read, decisions and measured results
- `examples/circles-16x9/`: a verified example run
