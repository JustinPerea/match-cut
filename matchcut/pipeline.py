"""The four stages: search -> detect -> render -> verify. State lives in
<run>/candidates.json so a person or agent can review the contact sheet and
drop candidates between detect and render."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import align, detect as det_mod
from .http import Client, RateLimited
from .sources import SOURCES, available
from .sources.base import Candidate

Image.MAX_IMAGE_PIXELS = 80_000_000
LOAD_MAX = 2400  # long side after load; detection and alignment work on this

PRESETS = {
    "circle": ["coin", "medal", "plate", "dish", "mirror", "medallion", "clock", "wheel"],
    "square": ["tile", "textile square", "game board", "box lid", "quilt block", "panel"],
}


SECRET_PARAMS = re.compile(r"((?:api_key|wskey|key|token)=)[^&\s]+", re.I)


def redact(s: str) -> str:
    """Errors are logged and stored in candidates.json; strip any key from them."""
    return SECRET_PARAMS.sub(r"\1REDACTED", s)


def log(msg: str) -> None:
    print(redact(msg), file=sys.stderr, flush=True)


# --- state ------------------------------------------------------------------

def state_path(run: Path) -> Path:
    return run / "candidates.json"


def load_state(run: Path) -> dict:
    p = state_path(run)
    if not p.exists():
        raise SystemExit(f"{p} not found; run `match-cut search {run}` first")
    return json.loads(p.read_text())


def save_state(run: Path, st: dict) -> None:
    tmp = state_path(run).with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False))
    tmp.replace(state_path(run))


def load_image(path: str | Path) -> np.ndarray:
    """Decode an untrusted image with Pillow's size guard, return BGR."""
    with Image.open(path) as im:
        im.draft("RGB", (LOAD_MAX, LOAD_MAX))
        im = im.convert("RGB")
        if max(im.size) > LOAD_MAX:
            im.thumbnail((LOAD_MAX, LOAD_MAX), Image.LANCZOS)
        arr = np.asarray(im)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def fingerprint(img: np.ndarray) -> np.ndarray:
    """32x32 grey thumbnail, zero mean, unit norm. Two images are the same
    picture when their fingerprints correlate above DUP_CORR."""
    g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    g -= g.mean()
    n = np.linalg.norm(g)
    return g / n if n else g


DUP_CORR = 0.97


# --- search -----------------------------------------------------------------

def search(run: Path, shape: str, queries: list[str] | None, sources: list[str], per_query: int,
           n_queries: int) -> dict:
    run.mkdir(parents=True, exist_ok=True)
    dl = run / "downloads"
    dl.mkdir(exist_ok=True)
    queries = queries or PRESETS.get(shape, [])[:n_queries]
    if not queries:
        raise SystemExit("no queries: pass --query")
    runnable, skipped = available(sources)
    for s in skipped:
        env, key = SOURCES[s][1], SOURCES[s][2]
        log(f"skip {s}: {env} not set (wrap the command in `~/.claude/scripts/with-key {key} -- ...` once that key exists)")
    client = Client()
    found: dict[str, dict] = {}
    report = {}
    for src in runnable:
        fn = SOURCES[src][0]
        got = 0
        try:
            for q in queries:
                for c in fn(client, q, per_query):
                    if c.id in found:
                        continue
                    found[c.id] = c.to_dict()
                    got += 1
            report[src] = got
            log(f"{src}: {got} public-domain/CC0 items")
        except RateLimited as e:
            report[src] = redact(f"rate limited after {got}: {e}")
            log(f"{src}: stopped, {e}")
        except Exception as e:  # one broken source must not end the run
            report[src] = redact(f"error after {got}: {type(e).__name__}: {e}")
            log(f"{src}: error {type(e).__name__}: {e}")

    cands, hashes = [], {}
    for d in found.values():
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", d["id"])[:120] + ".img"
        dest = dl / name
        try:
            client.download(d["image_url"], str(dest))
            img = load_image(dest)
        except RateLimited as e:
            log(f"download stopped for {d['source']}: {e}")
            dest.unlink(missing_ok=True)
            continue
        except Exception as e:
            log(f"drop {d['id']}: {type(e).__name__}: {e}")
            dest.unlink(missing_ok=True)
            continue
        h = fingerprint(img)
        dup = next((k for k, v in hashes.items() if float((h * v).sum()) >= DUP_CORR), None)
        if dup:
            log(f"drop {d['id']}: duplicate of {dup}")
            dest.unlink(missing_ok=True)
            continue
        hashes[d["id"]] = h
        d["file"] = str(dest.relative_to(run))
        d["width"], d["height"] = img.shape[1], img.shape[0]
        cands.append(d)
    for i, d in enumerate(cands):
        d["index"] = i
    st = {"shape": shape, "queries": queries, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
          "sources": report, "skipped_sources": skipped, "candidates": cands}
    save_state(run, st)
    log(f"{len(cands)} candidates downloaded to {dl}")
    return st


# --- detect -----------------------------------------------------------------

def detect(run: Path, min_score: float) -> dict:
    st = load_state(run)
    for d in st["candidates"]:
        if not d.get("file"):  # removed by an earlier render's cleanup
            continue
        img = load_image(run / d["file"])
        det = det_mod.detect(img, st["shape"])
        d["detection"] = det.to_dict() if det else None
        d["passed"] = bool(det and det.score >= min_score)
    st["min_score"] = min_score
    save_state(run, st)
    contact_sheet(run, st)
    n = sum(d["passed"] for d in st["candidates"])
    log(f"{n}/{len(st['candidates'])} passed min score {min_score}; contact sheet: {run / 'contact-sheet.jpg'}")
    return st


def contact_sheet(run: Path, st: dict, cell: int = 260, cols: int = 8) -> Path:
    cands = st["candidates"]
    rows = max(1, -(-len(cands) // cols))
    label_h = 34
    sheet = np.full((rows * (cell + label_h), cols * cell, 3), 24, np.uint8)
    for i, d in enumerate(cands):
        if not d.get("file"):
            continue
        img = load_image(run / d["file"])
        h, w = img.shape[:2]
        k = (cell - 8) / max(h, w)
        thumb = cv2.resize(img, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA)
        det = d.get("detection")
        color = (80, 220, 80) if d.get("passed") else (60, 60, 230)
        if det:
            pts = (det_mod.outline(det_mod.Detection.from_dict(det)) * k).astype(np.int32)
            cv2.polylines(thumb, [pts], True, color, 2, cv2.LINE_AA)
            c = (int(det["cx"] * k), int(det["cy"] * k))
            cv2.drawMarker(thumb, c, color, cv2.MARKER_CROSS, 10, 1)
        r, cidx = divmod(i, cols)
        y0, x0 = r * (cell + label_h), cidx * cell
        ty, tx = y0 + (cell - thumb.shape[0]) // 2, x0 + (cell - thumb.shape[1]) // 2
        sheet[ty:ty + thumb.shape[0], tx:tx + thumb.shape[1]] = thumb
        score = f"{det['score']:.2f}" if det else "none"
        cv2.putText(sheet, f"#{d['index']} {d['source']} {score}", (x0 + 6, y0 + cell + 22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    out = run / "contact-sheet.jpg"
    cv2.imwrite(str(out), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return out


# --- render -----------------------------------------------------------------

def _parse_idx(s: str | None) -> set[int]:
    if not s:
        return set()
    return {int(x) for x in re.split(r"[,\s]+", s.strip()) if x}


def roundtrip_error(frame: np.ndarray, shape: str, frame_w: int, frame_h: int, size: float) -> float | None:
    """Detect the shape again in an aligned frame; return the worst of centre and
    size error in px. Catches a detector that locked onto the wrong circle (an
    inner well, one coin of a pair, an oblique coin)."""
    d = det_mod.detect(frame, shape)
    if d is None:
        return None
    ts = size * min(frame_w, frame_h) / 2
    return max(abs(d.cx - frame_w / 2), abs(d.cy - frame_h / 2), abs(d.size - ts))


_client: Client | None = None


def fetch_large(run: Path, d: dict) -> bool:
    """Swap a candidate's web-size image for the source's larger one, scaling its
    detection to match. Done only for picks that would otherwise need upscaling,
    so each source is asked for a few large images, not one per candidate."""
    global _client
    _client = _client or Client()
    small = run / d["file"]
    dest = small.with_name(small.stem + ".large.img")
    try:
        _client.download(d["extra"]["image_url_large"], str(dest))
        img = load_image(dest)
    except Exception as e:
        log(f"#{d['index']}: large image unavailable ({type(e).__name__}: {e})")
        dest.unlink(missing_ok=True)
        return False
    k = img.shape[1] / d["width"]
    det = d["detection"]
    det["cx"], det["cy"], det["size"] = det["cx"] * k, det["cy"] * k, det["size"] * k
    d["file"] = str(dest.relative_to(run))  # the web-size file stays until `clean`
    d["width"], d["height"] = img.shape[1], img.shape[0]
    d["large"] = True
    log(f"#{d['index']}: fetched the larger image ({img.shape[1]}x{img.shape[0]})")
    return True


def select(run: Path, st: dict, cuts: int, frame_w: int, frame_h: int, size: float, drop: set[int],
           only: list[int] | None, min_coverage: float, max_upscale: float, fill: str = "smear",
           roundtrip_tol: float | None = 0.016) -> list[dict]:
    """roundtrip_tol is a fraction of the target radius (or half-side)."""
    """Candidates that pass detection, coverage and upscale checks, interleaved
    across sources (best score first within each)."""
    pool = []
    for d in st["candidates"]:
        if d["index"] in drop or not d.get("detection") or not d.get("file"):
            continue
        if only is None and not d.get("passed"):
            continue
        if only is not None and d["index"] not in only:
            continue
        det = det_mod.Detection.from_dict(d["detection"])
        m = align.matrix(det, frame_w, frame_h, size)
        if align.scale_of(m) > max_upscale and (d.get("extra") or {}).get("image_url_large") and not d.get("large"):
            if fetch_large(run, d):
                save_state(run, st)
                det = det_mod.Detection.from_dict(d["detection"])
                m = align.matrix(det, frame_w, frame_h, size)
        d["_scale"] = align.scale_of(m)
        d["_coverage"] = align.coverage(m, d["width"], d["height"], frame_w, frame_h)
        if d["_scale"] > max_upscale:
            log(f"skip #{d['index']}: needs {d['_scale']:.2f}x upscale (max {max_upscale})")
            continue
        if d["_coverage"] < min_coverage:
            log(f"skip #{d['index']}: covers {d['_coverage']:.0%} of the frame (min {min_coverage:.0%})")
            continue
        if roundtrip_tol is not None:
            tol_px = roundtrip_tol * size * min(frame_w, frame_h) / 2
            frame = align.render(load_image(run / d["file"]), det, frame_w, frame_h, size, fill)
            err = roundtrip_error(frame, det.shape, frame_w, frame_h, size)
            d["_roundtrip_px"] = err
            if err is None or err > tol_px:
                log(f"skip #{d['index']}: aligned frame re-detects {'nothing' if err is None else f'{err:.1f} px off'} (max {tol_px:.1f})")
                continue
        pool.append(d)
    if only is not None:
        order = {v: i for i, v in enumerate(only)}
        return sorted(pool, key=lambda d: order[d["index"]])[:cuts]
    by_src: dict[str, list[dict]] = {}
    for d in sorted(pool, key=lambda d: -d["detection"]["score"]):
        by_src.setdefault(d["source"], []).append(d)
    out = []
    while len(out) < cuts and any(by_src.values()):
        for src in sorted(by_src, key=lambda s: -len(by_src[s])):
            if by_src[src] and len(out) < cuts:
                out.append(by_src[src].pop(0))
    return out


def encode(frames: list[np.ndarray], counts: list[int], fps: int, out: Path, crf: int) -> None:
    h, w = frames[0].shape[:2]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
           "-pix_fmt", "yuv420p", "-g", str(fps), "-movflags", "+faststart", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f, n in zip(frames, counts):
        buf = np.ascontiguousarray(f).tobytes()
        for _ in range(n):
            p.stdin.write(buf)
    p.stdin.close()
    if p.wait() != 0:
        raise SystemExit("ffmpeg failed")


def credit_line(d: dict) -> str:
    parts = [d.get("title") or "Untitled"]
    if d.get("creator"):
        parts.append(d["creator"])
    if d.get("date"):
        parts.append(d["date"])
    parts.append(d.get("institution") or "")
    return ". ".join(p.strip().rstrip(".") for p in parts if p) + f". {d['rights']}. {d['source_url']}"


def render(run: Path, aspect: str, cuts: int, duration: float | None, per_cut: float | None, fps: int, size: float,
           fill: str, drop: str | None, only: str | None, min_coverage: float, max_upscale: float, crf: int,
           max_mb: float, out: Path | None, roundtrip_tol: float | None = 0.016) -> dict:
    st = load_state(run)
    if aspect not in align.ASPECTS:
        raise SystemExit(f"aspect must be one of {', '.join(align.ASPECTS)}")
    W, H = align.ASPECTS[aspect]
    only_list = [int(x) for x in re.split(r"[,\s]+", only.strip()) if x] if only else None
    chosen = select(run, st, cuts, W, H, size, _parse_idx(drop), only_list, min_coverage, max_upscale, fill,
                    None if only_list else roundtrip_tol)
    if len(chosen) < 3:
        raise SystemExit(f"only {len(chosen)} usable candidates; search more (more --query or --per-query) or relax --min-score")
    if len(chosen) < cuts:
        log(f"warning: {len(chosen)} usable candidates, fewer than the {cuts} cuts asked for")
    n = len(chosen)
    if per_cut:
        duration = per_cut * n
    duration = duration or 5.0
    counts = align.frame_counts(n, round(duration * fps))
    frames = [align.render(load_image(run / d["file"]), det_mod.Detection.from_dict(d["detection"]), W, H, size, fill)
              for d in chosen]
    out = out or run / "match-cut.mp4"
    while True:
        encode(frames, counts, fps, out, crf)
        mb = out.stat().st_size / 1e6
        if mb <= max_mb or crf >= 40:
            break
        log(f"{mb:.2f} MB > {max_mb} MB at crf {crf}; re-encoding at crf {crf + 3}")
        crf += 3

    credits = []
    t = 0
    for d, c in zip(chosen, counts):
        credits.append({k: d.get(k) for k in ("index", "id", "source", "title", "creator", "date", "institution",
                                                "source_url", "image_url", "rights")} |
                       {"start_s": round(t / fps, 3), "duration_s": round(c / fps, 3)})
        t += c
    meta = {"video": out.name, "shape": st["shape"], "aspect": aspect, "width": W, "height": H, "fps": fps,
            "frames": sum(counts), "duration_s": sum(counts) / fps, "cuts": n, "size": size, "crf": crf,
            "bytes": out.stat().st_size, "target": {"cx": W / 2, "cy": H / 2, "size_px": size * min(W, H) / 2},
            "items": credits}
    (run / "credits.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    lines = [f"Images in {out.name}, in order of appearance. Each is public domain or CC0 per its source.", ""]
    lines += [f"{i + 1}. {credit_line(d)}" for i, d in enumerate(credits)]
    (run / "credits.txt").write_text("\n".join(lines) + "\n")

    st["render"] = {"video": str(out), "chosen": [d["index"] for d in chosen], "aspect": aspect, "size": size}
    for d in st["candidates"]:
        for k in ("_scale", "_coverage", "_roundtrip_px"):
            d.pop(k, None)
    save_state(run, st)
    log(f"wrote {out} ({out.stat().st_size / 1e6:.2f} MB, {n} cuts, {sum(counts)} frames at {fps} fps)")
    return meta


# --- verify -----------------------------------------------------------------

def verify(run: Path, tolerance: float = 0.025) -> dict:
    """Pass when every cut's measured centre and size are within `tolerance` x
    the target radius (6.3 px at 720 high, 9.5 px at 1080)."""
    meta = json.loads((run / "credits.json").read_text())
    video = run / meta["video"]
    cap = cv2.VideoCapture(str(video))
    nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W, H = meta["width"], meta["height"]
    tx, ty, ts = meta["target"]["cx"], meta["target"]["cy"], meta["target"]["size_px"]
    tolerance_px = round(tolerance * ts, 1)
    rows, thumbs = [], []
    fps = meta["fps"]
    for it in meta["items"]:
        mid = round((it["start_s"] + it["duration_s"] / 2) * fps)
        cap.set(cv2.CAP_PROP_POS_FRAMES, mid)
        ok, frame = cap.read()
        if not ok:
            rows.append({"index": it["index"], "frame": mid, "error": "could not read frame"})
            continue
        d = det_mod.detect(frame, meta["shape"])
        row = {"index": it["index"], "frame": mid}
        if d:
            row |= {"cx": round(d.cx, 1), "cy": round(d.cy, 1), "size": round(d.size, 1), "score": d.score,
                    "dx": round(d.cx - tx, 1), "dy": round(d.cy - ty, 1), "dsize": round(d.size - ts, 1)}
            row["ok"] = bool(max(abs(row["dx"]), abs(row["dy"]), abs(row["dsize"])) <= tolerance_px)
        else:
            row["ok"] = False
            row["error"] = "no detection in rendered frame"
        rows.append(row)
        th = frame.copy()
        pts = det_mod.circle_points(tx, ty, ts, 240) if meta["shape"] == "circle" else det_mod.square_points(tx, ty, ts, 0, 240)
        cv2.polylines(th, [pts.astype(np.int32)], True, (0, 0, 255), 2, cv2.LINE_AA)
        cv2.drawMarker(th, (int(tx), int(ty)), (0, 0, 255), cv2.MARKER_CROSS, 24, 2)
        k = 240 / H
        thumbs.append(cv2.resize(th, (int(W * k), 240), interpolation=cv2.INTER_AREA))
    cap.release()
    per_row = 6
    strip_rows = []
    for i in range(0, len(thumbs), per_row):
        chunk = thumbs[i:i + per_row]
        while len(chunk) < per_row:
            chunk.append(np.full_like(thumbs[0], 24))
        strip_rows.append(np.hstack([np.pad(t, ((4, 4), (4, 4), (0, 0)), constant_values=24) for t in chunk]))
    cv2.imwrite(str(run / "frame-strip.jpg"), np.vstack(strip_rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    res = {"video": str(video), "frames": nframes, "expected_frames": meta["frames"], "tolerance_px": tolerance_px,
           "all_ok": bool(all(r.get("ok") for r in rows) and nframes == meta["frames"]), "cuts": rows}
    (run / "verify.json").write_text(json.dumps(res, indent=2))
    return res


# --- clean ------------------------------------------------------------------

def clean(run: Path) -> int:
    """Delete candidate downloads the last render did not use. Run it once the
    picks are final: a later render with --drop needs the other candidates."""
    st = load_state(run)
    if "render" not in st:
        raise SystemExit("no render yet; nothing to compare against")
    keep = {st["candidates"][i]["file"] for i in st["render"]["chosen"]}
    removed = 0
    for p in (run / "downloads").iterdir():
        if str(p.relative_to(run)) not in keep:
            removed += p.stat().st_size
            p.unlink()
    for d in st["candidates"]:
        if d.get("file") and d["file"] not in keep:
            d["file"] = None
    save_state(run, st)
    log(f"clean: removed {removed / 1e6:.1f} MB of unused candidate downloads; kept the {len(keep)} images the video uses")
    return removed
