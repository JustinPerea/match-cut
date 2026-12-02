"""Alignment: one affine transform per image that puts the detected shape's centre
on the frame's centre and its size at a fixed fraction of the frame height."""

from __future__ import annotations

import cv2
import numpy as np

from .detect import Detection, border_color

ASPECTS = {"16:9": (1280, 720), "1:1": (1080, 1080), "9:16": (1080, 1920)}


def matrix(det: Detection, frame_w: int, frame_h: int, size: float) -> np.ndarray:
    """2x3 affine. `size` is the shape's diameter (or side) as a fraction of the
    frame's shorter side. Rotation (squares only) turns the shape axis-aligned."""
    target_half = size * min(frame_w, frame_h) / 2
    s = target_half / det.size
    # Same convention as cv2.getRotationMatrix2D, built in float64.
    t = np.radians(det.angle)
    a, b = s * np.cos(t), s * np.sin(t)
    return np.array([[a, b, frame_w / 2 - a * det.cx - b * det.cy],
                     [-b, a, frame_h / 2 + b * det.cx - a * det.cy]], np.float64)


def scale_of(m: np.ndarray) -> float:
    return float(np.hypot(m[0, 0], m[1, 0]))


def apply(m: np.ndarray, x: float, y: float) -> tuple[float, float]:
    v = m @ np.array([x, y, 1.0])
    return float(v[0]), float(v[1])


def coverage(m: np.ndarray, src_w: int, src_h: int, frame_w: int, frame_h: int) -> float:
    """Fraction of the output frame that real source pixels cover."""
    k = 0.25  # measure at quarter resolution
    mk = m.copy()
    mk[:, :] *= k
    ones = np.full((src_h, src_w), 255, np.uint8)
    w, h = max(1, int(frame_w * k)), max(1, int(frame_h * k))
    warped = cv2.warpAffine(ones, mk, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
    return float((warped > 0).mean())


def render(img: np.ndarray, det: Detection, frame_w: int, frame_h: int, size: float, fill: str = "smear",
           feather: float = 0.04) -> np.ndarray:
    """The aligned frame. Areas outside the source get its replicated, blurred
    border (`smear`), the backdrop's median colour (`border`) or a blurred,
    scaled-to-cover copy of the image (`blur`). The
    source's own edges fade into the fill over `feather` x the frame's short
    side, so no hard rectangle shows."""
    m = matrix(det, frame_w, frame_h, size)
    interp = cv2.INTER_AREA if scale_of(m) < 1 else cv2.INTER_CUBIC
    if fill == "blur":
        h, w = img.shape[:2]
        k = max(frame_w / w, frame_h / h)
        bg = cv2.resize(img, (int(w * k) + 1, int(h * k) + 1))
        y0, x0 = (bg.shape[0] - frame_h) // 2, (bg.shape[1] - frame_w) // 2
        bg = cv2.GaussianBlur(bg[y0:y0 + frame_h, x0:x0 + frame_w], (0, 0), 25).astype(np.float32)
    elif fill == "smear":
        # Replicate the source's border outward, then blur hard: backdrop
        # gradients and tints carry on past the photo's edge.
        sm = cv2.warpAffine(img, m, (frame_w, frame_h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        bg = cv2.GaussianBlur(sm, (0, 0), 0.06 * min(frame_w, frame_h)).astype(np.float32)
    else:
        color = border_color(img).astype(np.float32)
        bg = np.empty((frame_h, frame_w, 3), np.float32)
        bg[:] = color
    fg = cv2.warpAffine(img, m, (frame_w, frame_h), flags=interp, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    alpha = cv2.warpAffine(np.ones(img.shape[:2], np.float32), m, (frame_w, frame_h), flags=cv2.INTER_LINEAR, borderValue=0)
    f = int(feather * min(frame_w, frame_h))
    if f > 0:
        # Fade inward from the source's edge: distance-to-outside, ramped over f px.
        inside = (alpha > 0.5).astype(np.uint8)
        # Frame edges are not source edges: do not fade where the source runs off-frame.
        pad = cv2.copyMakeBorder(inside, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
        dist = cv2.distanceTransform(pad, cv2.DIST_L2, 5)[1:-1, 1:-1]
        alpha = np.clip(dist / f, 0, 1)
        alpha = alpha * alpha * (3 - 2 * alpha)  # smoothstep
    a = alpha[:, :, None]
    return np.clip(fg * a + bg * (1 - a), 0, 255).astype(np.uint8)


def frame_counts(cuts: int, total_frames: int) -> list[int]:
    """Integer frames per cut, summing exactly to total_frames; any remainder goes
    to the earliest cuts."""
    if cuts <= 0 or total_frames < cuts:
        raise ValueError("need at least one frame per cut")
    base, rem = divmod(total_frames, cuts)
    return [base + (1 if i < rem else 0) for i in range(cuts)]
