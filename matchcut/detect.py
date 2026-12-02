"""Find one shape (circle or square) in an image, with its centre, size and a
confidence score in [0, 1].

Primary path: segment the object from its backdrop (museum photos are mostly an
object on a plain ground), then score each blob's shape. Fallback: Hough circles
(circles only). Every detection, from either path, must also have edge support:
the fraction of points on the fitted outline that sit on an image edge.

score = min(shape terms..., edge support). One number, one threshold.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import cv2
import numpy as np

WORK = 800  # long side, in px, that detection runs at


@dataclass
class Detection:
    shape: str
    cx: float
    cy: float
    size: float      # circle: radius. square: half the side.
    angle: float     # square: degrees to rotate so its sides are axis-aligned. circle: 0.
    score: float
    method: str
    terms: dict

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Detection":
        return cls(**d)


def _work(img: np.ndarray) -> tuple[np.ndarray, float]:
    h, w = img.shape[:2]
    k = min(1.0, WORK / max(h, w))
    if k < 1.0:
        img = cv2.resize(img, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
    return img, k


def border_color(img: np.ndarray, band: float = 0.04) -> np.ndarray:
    """Median BGR of the image's outer band: a good estimate of a plain backdrop."""
    h, w = img.shape[:2]
    b = max(2, int(min(h, w) * band))
    px = np.concatenate([img[:b].reshape(-1, 3), img[-b:].reshape(-1, 3),
                         img[:, :b].reshape(-1, 3), img[:, -b:].reshape(-1, 3)])
    return np.median(px, axis=0)


def _foreground(img: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    bg = border_color(lab.astype(np.uint8)).astype(np.float32)
    dist = np.linalg.norm(lab - bg, axis=2)
    dist = cv2.GaussianBlur(dist, (5, 5), 0)
    d8 = np.clip(dist * 2, 0, 255).astype(np.uint8)
    t, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t = max(t, 24)  # a backdrop with no object should not split on noise
    mask = (d8 > t).astype(np.uint8) * 255
    k = max(3, int(min(img.shape[:2]) * 0.01) | 1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)), iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return mask


def refine_circle(raw_edges: np.ndarray, cx: float, cy: float, r: float, band: float = 0.06,
                  iters: int = 3) -> tuple[float, float, float]:
    """Least-squares (Kasa) circle fit to the edge pixels within +-band*r of the
    current circle, repeated a few times. Sharpens Hough's coarse centre and the
    contour path's area-based radius to sub-pixel agreement with the outline."""
    ys, xs = np.nonzero(raw_edges)
    if len(xs) < 30:
        return cx, cy, r
    xs, ys = xs.astype(np.float64), ys.astype(np.float64)
    for _ in range(iters):
        d = np.hypot(xs - cx, ys - cy)
        sel = np.abs(d - r) <= band * r
        if sel.sum() < 30:
            break
        x, y = xs[sel], ys[sel]
        # Edge points must surround the centre, or the fit drifts toward one arc.
        ang = np.arctan2(y - cy, x - cx)
        if len(np.unique(np.floor((ang + np.pi) / (np.pi / 8)))) < 12:
            break
        A = np.stack([x, y, np.ones_like(x)], 1)
        b = x * x + y * y
        (c0, c1, c2), *_ = np.linalg.lstsq(A, b, rcond=None)
        ncx, ncy = c0 / 2, c1 / 2
        nr = math.sqrt(max(c2 + ncx * ncx + ncy * ncy, 0))
        if not nr or abs(nr - r) > 0.1 * r or math.hypot(ncx - cx, ncy - cy) > 0.1 * r:
            break
        cx, cy, r = ncx, ncy, nr
    return cx, cy, r


def _edges(img: np.ndarray, tol: int) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    # Thresholds from the image's own Otsu split, floored so flat images do not
    # turn noise into edges.
    otsu, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    hi = max(40.0, min(200.0, otsu))
    e = cv2.Canny(gray, hi * 0.4, hi)
    # Colour edges too: a gold coin on a grey ground can differ in hue more than in brightness.
    lab = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2LAB)
    for ch in (1, 2):
        e |= cv2.Canny(lab[:, :, ch], 20, 50)
    if tol > 0:
        e = cv2.dilate(e, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * tol + 1, 2 * tol + 1)))
    return e


def _refined(img, raw, best):
    s, cx, cy, r, terms = best
    cx, cy, r = refine_circle(raw, cx, cy, r)
    return s, cx, cy, r, terms


def _support(edges: np.ndarray, pts: np.ndarray) -> float:
    h, w = edges.shape
    xs = np.round(pts[:, 0]).astype(int)
    ys = np.round(pts[:, 1]).astype(int)
    inside = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
    if not inside.any():
        return 0.0
    hits = edges[ys[inside], xs[inside]] > 0
    return float(hits.sum()) / len(pts)


def circle_support(edges: np.ndarray, cx, cy, r, band: float = 0.04, n: int = 180) -> float:
    """Fraction of n angles with an edge pixel within +-band*r of the circle."""
    hits = np.zeros(n, bool)
    for f in np.linspace(1 - band, 1 + band, 9):
        pts = circle_points(cx, cy, r * f, n)
        h, w = edges.shape
        xs = np.clip(np.round(pts[:, 0]).astype(int), 0, w - 1)
        ys = np.clip(np.round(pts[:, 1]).astype(int), 0, h - 1)
        hits |= edges[ys, xs] > 0
    return float(hits.mean())


def circle_points(cx, cy, r, n=180) -> np.ndarray:
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], axis=1)


def square_points(cx, cy, half, angle_deg, n=180) -> np.ndarray:
    t = np.linspace(-1, 1, n // 4, endpoint=False)
    sides = [np.stack([t, -np.ones_like(t)], 1), np.stack([np.ones_like(t), t], 1),
             np.stack([-t, np.ones_like(t)], 1), np.stack([-np.ones_like(t), -t], 1)]
    p = np.concatenate(sides) * half
    a = math.radians(angle_deg)
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    return p @ rot.T + [cx, cy]


def _touches_border(cx, cy, r, w, h, margin=2) -> bool:
    return cx - r < margin or cy - r < margin or cx + r > w - margin or cy + r > h - margin


def _circle_blobs(img, edges, min_frac):
    h, w = img.shape[:2]
    mask = _foreground(img)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cnts:
        if cv2.contourArea(c) < min_frac * w * h or len(c) < 20:
            continue
        hull = cv2.convexHull(c)
        ha, hp = cv2.contourArea(hull), cv2.arcLength(hull, True)
        (ex, ey), er = cv2.minEnclosingCircle(hull)
        if _touches_border(ex, ey, er, w, h):
            continue
        fill = ha / (math.pi * er * er)
        mo = cv2.moments(hull)
        cx, cy = mo["m10"] / mo["m00"], mo["m01"] / mo["m00"]
        r = math.sqrt(ha / math.pi)  # equal-area radius sits on the outline of a near-circle
        circ = 4 * math.pi * ha / (hp * hp) if hp else 0
        if len(hull) >= 5:
            (_, _), (ma, mb), _ = cv2.fitEllipse(hull)
            axis = min(ma, mb) / max(ma, mb) if max(ma, mb) else 0
        else:
            axis = 0
        sup = circle_support(edges, cx, cy, r)
        terms = {"fill": round(fill, 3), "circularity": round(circ, 3), "axis_ratio": round(axis, 3), "edge_support": round(sup, 3)}
        out.append((min(terms.values()), cx, cy, r, terms))
    return out


def _circle_hough(img, edges, min_frac):
    h, w = img.shape[:2]
    gray = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    m = min(h, w)
    found = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT_ALT, dp=1.5, minDist=m / 4, param1=300, param2=0.8,
                             minRadius=int(m * math.sqrt(min_frac / math.pi)), maxRadius=int(m * 0.5))
    out = []
    if found is None:
        return out
    for cx, cy, r in found.reshape(-1, 3):
        if _touches_border(cx, cy, r, w, h):
            continue
        sup = circle_support(edges, cx, cy, r)
        # Contrast between a ring just inside and just outside: a real disc differs from its ground.
        ring_in = circle_points(cx, cy, r * 0.9, 90)
        ring_out = circle_points(cx, cy, r * 1.1, 90)
        def mean_at(p):
            xs = np.clip(np.round(p[:, 0]).astype(int), 0, w - 1)
            ys = np.clip(np.round(p[:, 1]).astype(int), 0, h - 1)
            return img[ys, xs].astype(np.float32)
        diff = np.linalg.norm(mean_at(ring_in) - mean_at(ring_out), axis=1)
        contrast = float(np.clip(np.median(diff) / 40.0, 0, 1))
        terms = {"edge_support": round(sup, 3), "contrast": round(contrast, 3)}
        out.append((min(terms.values()), float(cx), float(cy), float(r), terms))
    return out


def _square_blobs(img, edges, min_frac):
    h, w = img.shape[:2]
    mask = _foreground(img)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cnts:
        if cv2.contourArea(c) < min_frac * w * h:
            continue
        hull = cv2.convexHull(c)
        (cx, cy), (rw, rh), ang = cv2.minAreaRect(hull)
        if min(rw, rh) <= 0:
            continue
        half = max(rw, rh) / 2
        if _touches_border(cx, cy, half * 1.42, w, h):
            continue
        fill = cv2.contourArea(hull) / (rw * rh)
        aspect = min(rw, rh) / max(rw, rh)
        approx = cv2.approxPolyDP(hull, 0.02 * cv2.arcLength(hull, True), True)
        corners = 1.0 if len(approx) == 4 else 0.6
        angle = ((ang + 45) % 90) - 45
        sup = _support(edges, square_points(cx, cy, half, angle))
        terms = {"fill": round(fill, 3), "aspect": round(aspect, 3), "corners": corners, "edge_support": round(sup, 3)}
        out.append((min(terms.values()), cx, cy, half, angle, terms))
    return out


def detect(img: np.ndarray, shape: str = "circle", min_frac: float = 0.02) -> Detection | None:
    """Best detection of `shape` in a BGR image, in the image's own pixel coordinates."""
    small, k = _work(img)
    tol = max(2, int(min(small.shape[:2]) * 0.006))
    edges = _edges(small, tol)
    raw = _edges(small, 0)
    if shape == "circle":
        blobs = _circle_blobs(small, edges, min_frac)
        best = max(blobs, key=lambda b: (b[0] >= 0.8, b[0] * math.sqrt(b[3])), default=None)
        method = "contour"
        if best is None or best[0] < 0.8:
            hough = _circle_hough(small, edges, min_frac)
            hb = max(hough, key=lambda b: (b[0] >= 0.85, b[3], b[0]), default=None)
            if hb is not None and (best is None or hb[0] > best[0]):
                best, method = hb, "hough"
        if best is None:
            return None
        s, cx, cy, r, terms = _refined(small, raw, best)
        return Detection("circle", cx / k, cy / k, r / k, 0.0, round(float(s), 3), method, terms)
    if shape == "square":
        blobs = _square_blobs(small, edges, min_frac)
        best = max(blobs, key=lambda b: (b[0] >= 0.8, b[0] * math.sqrt(b[3])), default=None)
        if best is None:
            return None
        s, cx, cy, half, ang, terms = best
        return Detection("square", cx / k, cy / k, half / k, float(ang), round(float(s), 3), "contour", terms)
    raise ValueError(f"unknown shape {shape!r}; supported: circle, square")


def outline(det: Detection) -> np.ndarray:
    if det.shape == "circle":
        return circle_points(det.cx, det.cy, det.size, 240)
    return square_points(det.cx, det.cy, det.size, det.angle, 240)
