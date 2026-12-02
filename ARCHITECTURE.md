# Architecture

match-cut makes a hard-cut video of many public-domain objects that share one shape,
each aligned to the same centre and size. The skill entry point is
`skills/match-cut/SKILL.md`, symlinked from `~/.claude/skills/match-cut`.

## Parts

- `bin/match-cut` runs `.venv/bin/python -I -m matchcut`. The `-I` is required:
  run directories hold downloaded, untrusted images.
- `matchcut/http.py` is the only network client. It sets a generic User-Agent,
  spaces requests per host, raises `RateLimited` on a 429 or CAPTCHA page, and
  downloads images with a size cap.
- `matchcut/sources/` holds one pure `parse_*` function per API (tested on fixtures)
  plus a `*_search` that makes the calls. `keyless.py` covers the Met, AIC, CMA,
  Commons, IA and LoC; `keyed.py` covers Smithsonian and Europeana, which run only
  when their env var is set by `with-key`.
- `matchcut/licence.py` holds one exact allowlist per source. Parsers call it;
  nothing else decides what is public domain.
- `matchcut/detect.py` returns a `Detection` (centre, size, angle, score, terms).
  Contour path: segment from the backdrop (Lab distance to the border median,
  Otsu), score each blob's hull. Hough fallback for circles. Both are checked
  for edge support and refit by least squares.
- `matchcut/align.py` builds the float64 affine (centre to frame centre, size to
  `size` × short side, squares rotated axis-aligned), measures coverage, renders
  the frame with feathered fill, and splits frames per cut.
- `matchcut/pipeline.py` runs the stages and keeps `candidates.json`. Render
  selects candidates round-robin across sources by score, after the coverage,
  upscale and round-trip checks.

## Pitfalls

- The Met retired `/v1/search` on 2026-10-01. Use `/v1.1/search`.
- LoC blocks for an hour above 20 requests a minute. Never loop on it.
- AIC's image server returns 403 to a UA containing `python-requests`.
- IA's search breaks on wildcards containing `/`; quote exact licence URLs.
- Hough likes inner circles (plate wells). The round-trip gate catches unstable
  detections but not a stable wrong circle, because it and `verify` share one
  detector. The contact sheet is the real guard.
- Commons `extmetadata.License` reports one template; the hidden licence
  categories are what catch a CC BY-SA photo that also carries a PD tag.
- All fetching goes through `Client._get`, which re-checks every redirect hop.
  Keyed sources send the key as a header; never put one in `params`.
- `verify` must detect on frames decoded from the MP4, not on the frames that
  were encoded, or it proves nothing.
- `clean` deletes unused downloads and sets their `file` to null; later stages skip
  those entries.
