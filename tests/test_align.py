import math

import cv2
import numpy as np
import pytest

from matchcut import align, detect
from matchcut.detect import Detection


def det(cx, cy, r, angle=0.0, shape="circle"):
    return Detection(shape, cx, cy, r, angle, 1.0, "test", {})


@pytest.mark.parametrize("aspect", list(align.ASPECTS))
@pytest.mark.parametrize("cx,cy,r", [(100, 80, 40), (1500, 900, 600), (333.3, 777.7, 123.4)])
def test_centre_and_size_map_to_target(aspect, cx, cy, r):
    W, H = align.ASPECTS[aspect]
    m = align.matrix(det(cx, cy, r), W, H, 0.7)
    assert align.apply(m, cx, cy) == pytest.approx((W / 2, H / 2), abs=1e-6)
    # a point on the circle lands on the target circle
    px, py = align.apply(m, cx + r, cy)
    assert math.hypot(px - W / 2, py - H / 2) == pytest.approx(0.7 * min(W, H) / 2, abs=1e-6)
    assert align.scale_of(m) == pytest.approx(0.7 * min(W, H) / 2 / r)


def test_rotation_makes_square_axis_aligned():
    d = det(200, 200, 50, angle=30, shape="square")
    m = align.matrix(d, 1280, 720, 0.5)
    corner = detect.square_points(200, 200, 50, 30, 8)[0]
    x, y = align.apply(m, *corner)
    # after alignment the corner is at (+-half, +-half) from centre
    half = 0.5 * 720 / 2
    assert abs(abs(x - 640) - half) < 1e-6 and abs(abs(y - 360) - half) < 1e-6


def test_coverage():
    W, H = 1280, 720
    # source exactly the frame size, identity-like mapping -> full coverage
    m = align.matrix(det(640, 360, 252), W, H, 0.7)
    assert align.coverage(m, W, H, W, H) == pytest.approx(1.0, abs=0.01)
    # tiny source -> small coverage
    m = align.matrix(det(50, 50, 50), W, H, 0.7)
    assert align.coverage(m, 100, 100, W, H) < 0.3


@pytest.mark.parametrize("cuts,total", [(12, 150), (10, 150), (15, 150), (7, 100), (1, 30)])
def test_frame_counts_exact(cuts, total):
    c = align.frame_counts(cuts, total)
    assert sum(c) == total and len(c) == cuts and max(c) - min(c) <= 1


def test_frame_counts_rejects_too_many_cuts():
    with pytest.raises(ValueError):
        align.frame_counts(20, 10)


def synthetic(w, h, cx, cy, r, bg=(200, 200, 200), fg=(40, 90, 160)):
    img = np.full((h, w, 3), bg, np.uint8)
    cv2.circle(img, (cx, cy), r, fg, -1, cv2.LINE_AA)
    cv2.circle(img, (cx - r // 3, cy - r // 4), r // 5, (230, 230, 230), -1)  # detail inside
    return img


@pytest.mark.parametrize("w,h,cx,cy,r", [(900, 700, 300, 380, 180), (1600, 1000, 1100, 420, 300)])
def test_detect_then_render_round_trip(w, h, cx, cy, r):
    img = synthetic(w, h, cx, cy, r)
    d = detect.detect(img, "circle")
    assert d and d.score > 0.9
    assert d.cx == pytest.approx(cx, abs=3) and d.cy == pytest.approx(cy, abs=3) and d.size == pytest.approx(r, abs=3)
    frame = align.render(img, d, 1280, 720, 0.7)
    d2 = detect.detect(frame, "circle")
    assert d2.cx == pytest.approx(640, abs=3) and d2.cy == pytest.approx(360, abs=3)
    assert d2.size == pytest.approx(0.7 * 720 / 2, abs=3)


def test_detect_rejects_square_as_circle():
    img = np.full((600, 600, 3), 210, np.uint8)
    cv2.rectangle(img, (150, 150), (450, 450), (30, 60, 120), -1)
    d = detect.detect(img, "circle")
    assert d is None or d.score < 0.85
    s = detect.detect(img, "square")
    assert s and s.score > 0.85 and s.size == pytest.approx(150, abs=4)


def test_detect_rejects_cropped_circle():
    img = synthetic(600, 600, 40, 300, 200)  # runs off the left edge
    d = detect.detect(img, "circle")
    assert d is None or d.score < 0.85 or abs(d.cx - 40) > 20
