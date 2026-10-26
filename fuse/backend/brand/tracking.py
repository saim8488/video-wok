"""Planar match-move: stick a logo onto a surface that moves in the plate.

Brands ask for this constantly — their mark on a passing van, a phone screen, a
billboard, a box someone is holding. The technique is a planar track: follow a
flat-ish region across frames, fit a homography to its motion, and warp the
logo through that same homography every frame.

**Scope, honestly.** This handles rigid, flat-ish surfaces. Cloth on a moving
person deforms and a single homography cannot represent that; it approximates
acceptably over a second or two and slides after that. A mesh warp is the fix
and it is not in this spike.

**The tracking is not what decides whether it looks real.** A perfectly tracked
logo that ignores the plate's lighting reads as a sticker. `composite()` does
the part that sells it — multiplying against the surface's own luminance,
feathering the edge, and matching grain.

Everything here is OpenCV on the CPU. No GPU, no model download.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

# Forward-backward error, in pixels, past which a tracked point is discarded.
# Tracking each point back to where it came from and checking it lands where it
# started is the cheapest reliable way to drop points that latched onto an
# occluder or a specular highlight. Without it a handful of bad points drag the
# homography and the logo swims.
MAX_FB_ERROR = 1.0

# Re-detect features once the surviving set falls below this fraction of the
# original. Re-anchoring costs a little accumulated drift but losing the plane
# entirely costs the shot.
REDETECT_BELOW = 0.55

MIN_POINTS = 12          # below this a homography is not worth fitting
RANSAC_THRESHOLD = 2.5   # px

# Geometry sanity bounds on the tracked quad. A high inlier ratio does NOT mean
# the track is good: point one of these at a non-planar region — an arbitrary
# rectangle in a 3D scene with parallax — and RANSAC happily locks onto some
# dominant motion that is not the surface. Inliers stay at 0.8-0.99 while the
# quad shears into a non-convex ribbon and the logo goes with it.
#
# These checks are the difference between failing loudly and shipping a shot
# where the mark slides off a wall. Confidence alone will not catch it.
MAX_AREA_RATIO = 6.0     # vs the anchor quad
MIN_AREA_RATIO = 1 / 6.0
MAX_ASPECT = 12.0        # longest edge / shortest edge

_LK_PARAMS = dict(
    winSize=(21, 21),
    maxLevel=4,
    criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01),
)


@dataclass
class Track:
    """The tracked surface, one quad per frame."""

    quads: list[np.ndarray] = field(default_factory=list)   # (4,2) float32
    inlier_ratio: list[float] = field(default_factory=list)
    point_count: list[int] = field(default_factory=list)
    redetects: int = 0
    lost_at: int | None = None                              # frame index or None
    degenerate: bool = False   # lost because the quad stopped being a plausible plane

    @property
    def frames(self) -> int:
        return len(self.quads)

    @property
    def held(self) -> bool:
        return self.lost_at is None

    def confidence(self) -> float:
        """Mean inlier ratio while the track held — a blunt quality number."""
        return float(np.mean(self.inlier_ratio)) if self.inlier_ratio else 0.0


def _quad_area(quad: np.ndarray) -> float:
    x, y = quad[:, 0], quad[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def quad_is_sane(quad: np.ndarray, reference_area: float) -> bool:
    """Is this still a plausible view of a flat rectangle?

    Checks convexity, area drift and edge aspect. A real plane seen through a
    real camera stays convex and changes area smoothly; a quad that has folded
    over itself or stretched into a sliver is describing something that is not
    a plane, and every frame after that is wrong regardless of how many inliers
    the homography found.
    """
    if not np.isfinite(quad).all():
        return False

    # Convexity: every cross product of consecutive edges must share a sign.
    edges = np.roll(quad, -1, axis=0) - quad
    crosses = np.cross(edges, np.roll(edges, -1, axis=0))
    if not (np.all(crosses > 0) or np.all(crosses < 0)):
        return False

    lengths = np.linalg.norm(edges, axis=1)
    if lengths.min() < 1e-3 or lengths.max() / lengths.min() > MAX_ASPECT:
        return False

    area = _quad_area(quad)
    if reference_area > 0:
        ratio = area / reference_area
        if ratio > MAX_AREA_RATIO or ratio < MIN_AREA_RATIO:
            return False
    return area > 1.0


def _mask_from_quad(shape: tuple[int, int], quad: np.ndarray) -> np.ndarray:
    mask = np.zeros(shape[:2], dtype=np.uint8)
    cv2.fillConvexPoly(mask, quad.astype(np.int32), 255)
    return mask


def _detect(gray: np.ndarray, quad: np.ndarray, count: int = 400) -> np.ndarray:
    """Corner features inside the quad only.

    Features outside the surface belong to whatever else is in the shot and
    move independently — including them is how a track ends up following the
    background instead of the plane it was given.
    """
    pts = cv2.goodFeaturesToTrack(
        gray, maxCorners=count, qualityLevel=0.01, minDistance=7,
        mask=_mask_from_quad(gray.shape, quad), blockSize=7,
    )
    return pts.reshape(-1, 2).astype(np.float32) if pts is not None else np.empty((0, 2), np.float32)


def _flow(prev_gray, gray, pts):
    """LK flow with a forward-backward consistency filter."""
    if len(pts) == 0:
        return np.empty((0, 2), np.float32), np.empty((0, 2), np.float32)
    fwd, st, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, pts.reshape(-1, 1, 2), None, **_LK_PARAMS)
    back, st2, _ = cv2.calcOpticalFlowPyrLK(gray, prev_gray, fwd, None, **_LK_PARAMS)
    fwd = fwd.reshape(-1, 2)
    back = back.reshape(-1, 2)
    good = (st.ravel() == 1) & (st2.ravel() == 1)
    good &= np.linalg.norm(pts - back, axis=1) < MAX_FB_ERROR
    return pts[good], fwd[good]


def first_trackable_frame(frames: list[np.ndarray], quad: np.ndarray,
                          limit: int | None = None, sustain: int = 4) -> int:
    """Index of the first frame from which `quad` stays trackable.

    Clips routinely open on black — a fade-in, a slate, a strobing intro.
    Starting a track there fails immediately and looks like a tracker problem
    when it is really a "there is nothing here yet" problem.

    `sustain` requires the region to hold texture for several consecutive
    frames. A single bright flash in an intro passes a one-frame check and then
    collapses on the very next frame, which is exactly what one of the test
    clips does.
    """
    quad = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    window = frames[:limit] if limit else frames
    run = 0
    for i, frame in enumerate(window):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if len(_detect(gray, quad)) >= MIN_POINTS:
            run += 1
            if run >= sustain:
                return i - sustain + 1
        else:
            run = 0
    return 0


def track_planar(frames: list[np.ndarray], quad: np.ndarray) -> Track:
    """Follow a planar region given its corners on the first frame.

    `quad` is 4 points, clockwise from top-left, in pixels. Homographies are
    estimated between consecutive frames and composed, rather than matched back
    to frame 0 — consecutive frames look alike, and a plane that rotates away
    from its original appearance stops matching the first frame long before it
    stops matching the previous one.
    """
    track = Track()
    if not frames:
        return track

    prev_gray = cv2.cvtColor(frames[0], cv2.COLOR_BGR2GRAY)
    quad = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    pts = _detect(prev_gray, quad)
    initial = len(pts)
    cumulative = np.eye(3, dtype=np.float64)
    base_quad = quad.copy()
    anchor_area = _quad_area(quad)

    track.quads.append(quad.copy())
    track.inlier_ratio.append(1.0)
    track.point_count.append(initial)

    if initial < MIN_POINTS:
        # Too little texture inside the quad to track at all. Fall through to
        # the padding below rather than returning here — an early return left
        # the track shorter than the clip and every caller indexing it by frame
        # hit an IndexError partway through compositing.
        track.lost_at = 0
        initial = 0

    for i in range(1, len(frames) if track.lost_at is None else 1):
        gray = cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)
        src, dst = _flow(prev_gray, gray, pts)

        if len(src) < MIN_POINTS:
            track.lost_at = i
            track.quads.append(track.quads[-1].copy())
            track.inlier_ratio.append(0.0)
            track.point_count.append(len(src))
            break

        H, inliers = cv2.findHomography(src, dst, cv2.RANSAC, RANSAC_THRESHOLD)
        if H is None:
            track.lost_at = i
            track.quads.append(track.quads[-1].copy())
            track.inlier_ratio.append(0.0)
            track.point_count.append(len(src))
            break

        ratio = float(inliers.sum()) / max(len(src), 1)
        cumulative = H @ cumulative
        current = cv2.perspectiveTransform(base_quad.reshape(-1, 1, 2).astype(np.float64), cumulative)
        current = current.reshape(4, 2).astype(np.float32)

        # Geometry check BEFORE accepting the frame. Inlier ratio cannot detect
        # a homography fitted to a non-planar region — the quad degenerates
        # while confidence stays high.
        if not quad_is_sane(current, anchor_area):
            track.lost_at = i
            track.degenerate = True
            track.quads.append(track.quads[-1].copy())
            track.inlier_ratio.append(ratio)
            track.point_count.append(len(src))
            break

        pts = dst[inliers.ravel().astype(bool)]

        # Re-anchor when too few points survive. The plane is re-detected on
        # the CURRENT frame and the cumulative homography is rebased onto it,
        # so the quad keeps its position while the point set is replaced.
        if len(pts) < max(MIN_POINTS, initial * REDETECT_BELOW):
            fresh = _detect(gray, current)
            if len(fresh) >= MIN_POINTS:
                pts = fresh
                initial = len(fresh)
                base_quad = current.copy()
                cumulative = np.eye(3, dtype=np.float64)
                track.redetects += 1

        track.quads.append(current)
        track.inlier_ratio.append(ratio)
        track.point_count.append(len(pts))
        prev_gray = gray

    # Pad so the track is always frame-aligned with the plate; callers should
    # check `lost_at` rather than discovering a short list downstream.
    while len(track.quads) < len(frames):
        track.quads.append(track.quads[-1].copy())
        track.inlier_ratio.append(0.0)
        track.point_count.append(0)

    return track


def track_rigid(frames: list[np.ndarray], quad: np.ndarray,
                max_scale: float = 4.0) -> Track:
    """Follow a SUBJECT — a head, a face, a held object — not a plane.

    Uses a similarity transform (translate + rotate + uniform scale) rather
    than a full homography. That is the correct motion model here and the
    reason matters: a character's head is small, deforming and often only
    tens of pixels across, and a homography has eight degrees of freedom to
    absorb that noise with. It will happily fit a perspective warp to a running
    animation's wobble and shear the badge off the face. A similarity has four,
    so the wobble has nowhere to go and the badge stays put.

    OpenCV 5.0 dropped CSRT and KCF from the main module and ships no legacy
    module, and the remaining Nano/ViT trackers need ONNX weights downloaded.
    This path needs no model at all and reuses the flow code the planar track
    is already verified against.
    """
    track = Track()
    if not frames:
        return track

    quad = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    prev_gray = cv2.cvtColor(frames[0], cv2.COLOR_BGR2GRAY)
    pts = _detect(prev_gray, quad, count=250)
    initial = len(pts)
    current = quad.copy()
    anchor_area = _quad_area(quad)

    track.quads.append(quad.copy())
    track.inlier_ratio.append(1.0)
    track.point_count.append(initial)

    if initial < MIN_POINTS:
        track.lost_at = 0
        initial = 0

    for i in range(1, len(frames) if track.lost_at is None else 1):
        gray = cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)
        src, dst = _flow(prev_gray, gray, pts)

        if len(src) < MIN_POINTS:
            track.lost_at = i
            track.quads.append(current.copy())
            track.inlier_ratio.append(0.0)
            track.point_count.append(len(src))
            break

        M, inliers = cv2.estimateAffinePartial2D(
            src, dst, method=cv2.RANSAC, ransacReprojThreshold=RANSAC_THRESHOLD,
            maxIters=2000, confidence=0.99)
        if M is None:
            track.lost_at = i
            track.quads.append(current.copy())
            track.inlier_ratio.append(0.0)
            track.point_count.append(len(src))
            break

        ratio = float(inliers.sum()) / max(len(src), 1) if inliers is not None else 0.0
        current = cv2.transform(current.reshape(-1, 1, 2), M).reshape(4, 2).astype(np.float32)

        area_ratio = _quad_area(current) / anchor_area if anchor_area > 0 else 1.0
        if not np.isfinite(current).all() or area_ratio > max_scale ** 2 or area_ratio < 1 / max_scale ** 2:
            track.lost_at = i
            track.degenerate = True
            track.quads.append(track.quads[-1].copy())
            track.inlier_ratio.append(ratio)
            track.point_count.append(len(src))
            break

        pts = dst[inliers.ravel().astype(bool)] if inliers is not None else dst

        # Subjects lose points fast — they rotate, they are occluded, they
        # animate. Re-detecting inside the CURRENT box keeps the lock alive.
        if len(pts) < max(MIN_POINTS, initial * REDETECT_BELOW):
            fresh = _detect(gray, current, count=250)
            if len(fresh) >= MIN_POINTS:
                pts = fresh
                initial = len(fresh)
                track.redetects += 1

        track.quads.append(current.copy())
        track.inlier_ratio.append(ratio)
        track.point_count.append(len(pts))
        prev_gray = gray

    while len(track.quads) < len(frames):
        track.quads.append(track.quads[-1].copy())
        track.inlier_ratio.append(0.0)
        track.point_count.append(0)

    return track


def badge_quad(quad: np.ndarray, logo_shape, scale: float = 1.0,
               offset: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """Place a logo-shaped quad onto a tracked box, keeping the logo's aspect.

    The tracked box has whatever aspect the subject does; the logo has its own.
    Warping the logo straight onto the box would squash it, so the box is used
    only for position, orientation and size. `offset` is in box widths/heights,
    so "just above the head" is the same instruction at any distance.
    """
    quad = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    ex = ((quad[1] - quad[0]) + (quad[2] - quad[3])) / 2.0
    ey = ((quad[3] - quad[0]) + (quad[2] - quad[1])) / 2.0
    bw, bh = float(np.linalg.norm(ex)), float(np.linalg.norm(ey))
    if bw < 1e-3 or bh < 1e-3:
        return quad
    ux, uy = ex / bw, ey / bh

    lh, lw = logo_shape[:2]
    width = bw * scale
    height = width * (lh / lw)
    centre = quad.mean(axis=0) + ux * (offset[0] * bw) + uy * (offset[1] * bh)
    hx, hy = ux * width / 2.0, uy * height / 2.0
    return np.array([centre - hx - hy, centre + hx - hy,
                     centre + hx + hy, centre - hx + hy], dtype=np.float32)


# ── Compositing ─────────────────────────────────────────────────────────────

def _feather(alpha: np.ndarray, radius: int) -> np.ndarray:
    """Soften a hard warp edge. A pixel-crisp edge over compressed footage is
    the single most obvious tell that something was pasted on."""
    if radius <= 0:
        return alpha
    k = radius * 2 + 1
    return cv2.GaussianBlur(alpha, (k, k), 0)


def composite(
    frame: np.ndarray,
    logo_rgba: np.ndarray,
    quad: np.ndarray,
    *,
    mode: str = "multiply",
    opacity: float = 1.0,
    feather: int = 2,
    grain: float = 0.0,
) -> np.ndarray:
    """Warp `logo_rgba` onto `quad` in `frame` and blend it into the surface.

    `mode`:
      - `normal`   — flat paste. Correct for emissive surfaces: a phone screen,
                     a lit sign, an LED board.
      - `multiply` — the logo darkens the plate rather than replacing it, so
                     the surface's own shading, folds and highlights show
                     through. This is what makes a mark look printed on a box
                     or a shirt instead of floating above it.
      - `screen`   — inverse, for adding light on a dark surface.
    """
    h, w = frame.shape[:2]
    lh, lw = logo_rgba.shape[:2]
    src = np.array([[0, 0], [lw, 0], [lw, lh], [0, lh]], dtype=np.float32)
    H = cv2.getPerspectiveTransform(src, quad.astype(np.float32))

    warped = cv2.warpPerspective(logo_rgba, H, (w, h), flags=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    logo_bgr = warped[:, :, :3].astype(np.float32)
    alpha = (warped[:, :, 3].astype(np.float32) / 255.0) * float(opacity)
    alpha = _feather(alpha, feather)[:, :, None]

    plate = frame.astype(np.float32)
    if mode == "multiply":
        blended = plate * (logo_bgr / 255.0)
    elif mode == "screen":
        blended = 255.0 - (255.0 - plate) * (255.0 - logo_bgr) / 255.0
    else:
        blended = logo_bgr

    if grain > 0:
        noise = np.random.normal(0, grain * 255.0, plate.shape).astype(np.float32)
        blended = blended + noise

    out = plate * (1.0 - alpha) + blended * alpha
    return np.clip(out, 0, 255).astype(np.uint8)


def draw_debug(frame: np.ndarray, quad: np.ndarray, color=(0, 230, 255), thickness=3) -> np.ndarray:
    """Outline the tracked quad — the diagnostic view for judging a track."""
    out = frame.copy()
    cv2.polylines(out, [quad.astype(np.int32)], True, color, thickness, cv2.LINE_AA)
    for p in quad.astype(np.int32):
        cv2.circle(out, tuple(p), thickness + 3, color, -1, cv2.LINE_AA)
    return out


# ── Video IO ────────────────────────────────────────────────────────────────

def read_frames(path, limit: int | None = None, scale: float = 1.0,
                start: int = 0) -> tuple[list[np.ndarray], float]:
    """Decode a clip to BGR frames. Returns (frames, fps).

    `start` skips leading frames — intros, fades and title cards live there and
    are not representative of the footage a track will actually run on.
    """
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    for _ in range(max(0, start)):
        if not cap.read()[0]:
            break
    frames = []
    while limit is None or len(frames) < limit:
        ok, frame = cap.read()
        if not ok:
            break
        if scale != 1.0:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        frames.append(frame)
    cap.release()
    return frames, fps
