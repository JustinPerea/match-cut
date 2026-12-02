"""Command line: match-cut {search,detect,render,verify,clean,make} RUN_DIR [options]"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import pipeline
from .sources import DEFAULT_SOURCES


def _search_args(p):
    p.add_argument("--shape", default="circle", choices=["circle", "square"])
    p.add_argument("--query", action="append", help="search term; repeat for several. Default: the shape's preset list")
    p.add_argument("--queries", type=int, default=3, help="how many preset queries to use when --query is not given (default 3)")
    p.add_argument("--sources", default=",".join(DEFAULT_SOURCES), help="comma list (default: all; keyed ones skip without a key)")
    p.add_argument("--per-query", type=int, default=6, help="items per source per query (default 6)")


def _detect_args(p):
    p.add_argument("--min-score", type=float, default=0.85, help="detection confidence bar, 0-1 (default 0.85)")


def _render_args(p):
    p.add_argument("--aspect", default="16:9", choices=["16:9", "1:1", "9:16"])
    p.add_argument("--cuts", type=int, default=12, help="number of cuts (default 12)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--duration", type=float, help="total seconds (default 5)")
    g.add_argument("--per-cut", type=float, help="seconds per cut; total = cuts x per-cut")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--size", type=float, default=0.7, help="shape diameter/side as a fraction of the frame's short side (default 0.7)")
    p.add_argument("--fill", default="smear", choices=["smear", "border", "blur"],
                   help="what fills the frame outside the source image: smear (its border, replicated and blurred; default), "
                        "border (the backdrop's median colour), blur (a blurred copy of the whole image)")
    p.add_argument("--drop", help="candidate numbers from the contact sheet to leave out, e.g. 3,7,12")
    p.add_argument("--only", help="use exactly these candidate numbers, in this order (overrides the score bar)")
    p.add_argument("--min-coverage", type=float, default=0.55, help="min fraction of the frame the source must cover (default 0.55)")
    p.add_argument("--max-upscale", type=float, default=2.0, help="max enlargement of the source image (default 2.0)")
    p.add_argument("--roundtrip", type=float, default=0.016,
                   help="re-detect the shape in each aligned frame; skip it if off by more than this fraction of the target radius "
                        "(default 0.016, 4 px at 720 high; 0 turns it off)")
    p.add_argument("--crf", type=int, default=22, help="x264 quality start point (default 22)")
    p.add_argument("--max-mb", type=float, default=4.0, help="re-encode at a higher crf until the file is under this (default 4)")
    p.add_argument("--out", type=Path, help="output MP4 (default RUN/match-cut.mp4)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="match-cut", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fns in {"search": [_search_args], "detect": [_detect_args], "render": [_render_args],
                      "verify": [], "clean": [], "make": [_search_args, _detect_args, _render_args]}.items():
        p = sub.add_parser(name)
        p.add_argument("run", type=Path, help="run directory")
        for f in fns:
            f(p)
        if name in ("verify", "make"):
            p.add_argument("--tolerance", type=float, default=0.025,
                           help="allowed offset of measured centre and size, as a fraction of the target radius (default 0.025)")
    a = ap.parse_args(argv)
    run = a.run.resolve()

    if a.cmd in ("search", "make"):
        pipeline.search(run, a.shape, a.query, [s for s in a.sources.split(",") if s], a.per_query, a.queries)
    if a.cmd in ("detect", "make"):
        pipeline.detect(run, a.min_score)
    if a.cmd in ("render", "make"):
        pipeline.render(run, a.aspect, a.cuts, a.duration, a.per_cut, a.fps, a.size, a.fill, a.drop, a.only,
                        a.min_coverage, a.max_upscale, a.crf, a.max_mb, a.out, a.roundtrip or None)
    if a.cmd == "clean":
        pipeline.clean(run)
        return 0
    if a.cmd in ("verify", "make"):
        res = pipeline.verify(run, a.tolerance)
        if a.cmd == "make":
            if res["all_ok"]:
                pipeline.clean(run)
            else:
                print("verify failed: candidates kept for a re-render with --drop; run `match-cut clean` when done")
        for r in res["cuts"]:
            print(json.dumps(r))
        print(f"frames {res['frames']}/{res['expected_frames']}; all within {res['tolerance_px']} px: {res['all_ok']}")
        print(f"frame strip: {run / 'frame-strip.jpg'}")
        return 0 if res["all_ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
