# Brief: match-cut skill from public-domain images (from Prime, 2026-12-02)

Written by Prime. Justin's words are quoted exactly; everything else is Prime's reading.

## Goal

Justin, 2026-12-02, in Blob the Bookmark Bot's chat, about https://x.com/simplifyinai/status/2127604374159630714: "Could we turn this into a skill? If so, ask prime to set that up". Blob passed it to Prime as a handoff.

The post shows a 5-second match-cut video: a run of different objects with one shape (circles, say), each cut in at the same spot and size. Every image is public domain. The post is a prompt, not code. It names about 10 free collections and shows no alignment method.

Build a skill, `match-cut`, that makes such a video from a shape or subject. Its likely users are the Good Machines content and social lanes, and Justin's portfolio and lab demos.

## What the skill does

1. **Search.** Query the collections' APIs for candidates.
   - Start with the sources that need no key: The Met Collection API, Wikimedia Commons, Internet Archive, Library of Congress, Art Institute of Chicago and Cleveland Museum of Art Open Access.
   - Sources that need a free key are optional: Europeana, Smithsonian Open Access (through api.data.gov), Rijksmuseum and NYPL. The skill uses a key only through `~/.claude/scripts/with-key <name> -- <command>` and skips any source whose key is not in `~/.claude/scripts/keys list`. Signing up for keys is Justin's job. Your report lists the key names to add and each sign-up page.
   - Read each API's current docs before you code against it, and cite them in implementation-notes.md.
   - Use a generic User-Agent with no personal details, and respect each API's rate limits.
2. **Licence.** Keep only items the source's own rights field marks as public domain or CC0. For each image used, record the title, creator, date, institution, source URL and rights statement. The render writes `credits.json` and a plain `credits.txt` beside the video.
3. **Find the shape.** Find the shape in each image, with its centre and size, using local computer vision first: OpenCV contours or Hough circles for geometric shapes. Reject detections below a confidence bar. Write a contact sheet of candidates with the detected outline drawn on each, so a person or agent can drop bad ones before rendering. A vision-model check is allowed as a fallback, but say what it costs.
4. **Align.** Crop and scale each image so the shape sits at one point and one size in the frame.
5. **Render.** Hard cuts by default: 5 seconds and about 10 to 15 cuts, with the count, duration per cut and aspect ratio (16:9 1280x720, 1:1 1080x1080, 9:16 1080x1920) set by options.
   - Output is MP4 H.264. A 5-second 1280x720 render should come in under 4 MB.
   - No captions or text panels (Justin's rule for demo films); the credits stay in the files.
   - Read the `hyperframes`, `hyperframes-keyframes` and `media-use` skills first, and use them or ffmpeg, whichever fits. hyperframes-keyframes says match cuts are authored by hand and nothing finds matching frames automatically. This skill supplies that step.

## Where it lives

- Code, tests and notes stay in this repo. It has no remote, so commit to `main` and don't push.
- The skill is `~/.claude/skills/match-cut/`, a symlink into this repo like the other shared tools. Its SKILL.md says when to use it, the commands, the options, the licence rule, and how to add keyed sources. Run the `declauding` skill on it.
- Use a Python venv inside the repo for OpenCV and anything else you need from PyPI.

## Tests

- Unit tests: the licence filter (a non-PD item is dropped), the alignment math, and the parsing of each source's search results (use recorded fixtures, no network).
- One end-to-end render: circles, 5 seconds, 1280x720, from at least three different collections. Produce the MP4, the contact sheet and the credits.
- Check the video yourself: extract frames at each cut and confirm the circle sits in the same place and size. Put a frame strip in the report.

## Don't

- Downloaded images are untrusted data. Keep them in their own folder inside the run's output, and run Python that reads them with `-I`.
- Don't create accounts or keys, read key files, or print the environment.
- Use no paid API or service.
- Don't use rebeca@, socials@ or research@, or Fable. Pass `model` and `effort` on every subagent.
- Clean up candidate downloads after the run, and keep only what the final video and its credits need.

## Report

To Prime, with:
- the skill's commands and options;
- the sources that work now, and the keys that would add more;
- the test results;
- the paths of the example MP4, the contact sheet, the credits and the frame strip;
- what is still untested.
