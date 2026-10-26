"""Gate: an image stuck to something in the client's own video, the whole way through.

    .venv\\python.exe backend\\scripts\\brand_overlay_demo.py
    .venv\\python.exe backend\\scripts\\brand_overlay_demo.py --keep-kit

Exits non-zero on any failure. Like `brand_mark_demo` it measures against
**ground truth** rather than against the pipeline's own answer: the clips are
`brand_track_spike`'s synthetic plates, so a tracked quad can be compared with
the quad the plate was drawn from, frame by frame, and a rendered image can be
found in the output by its colour and compared with where the panel really was.

What it checks, and why each is here:

- **Tracking both ways from a box drawn mid-clip.** The box goes on frame 45 of
  90, so half the track runs backwards. A backward pass that is a frame out, or
  that reverses the wrong list, still produces a smooth plausible track; only
  ground truth notices.
- **The rendered image sits on the panel on every frame it is drawn.** Found by
  colour (flat magenta, which the plate never contains) and compared with the
  truth quad. A one-frame desync on the pan fixture is ~4px, well over the
  tolerance; the render and the tracker must count frames the same way.
- **The output is the clip:** same frame count, same size, and the audio is
  still there. A render that dropped the sound would pass every visual check.
- **A still asked for frame N is frame N** as a sequential read sees it, which
  is the claim that lets the box be drawn on a seeked still and tracked from a
  sequential decode.
- **An object that leaves the frame is not a rejection.** The covered span is
  reported with a reason, and the image fades rather than cutting out.
- **A box with nothing in it is refused, by name, before any tracking.**
- **A render goes stale when what it rendered changes**, and comes back when
  the change is undone (it is keyed by content, not by time).
- **A track stops at a cut and never crosses it.** A fixture cuts from the pan
  to the tilt at frame 90; the box drawn in the first shot must end at frame 89
  with nothing to explain, a second box covers the second shot, and the render
  puts the image on the right panel on both sides of the cut.
- **A new box in a shot replaces that shot's box**, and removing one leaves the
  other shots alone.
- **A new clip forgets every box.**
- **The prompt names things and never draws them:** the overlay reply is offered
  only when asked for, is rebuilt from the kit's own names, and a format picked
  by the person keeps it out entirely.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2                                       # noqa: E402
import numpy as np                               # noqa: E402
from PIL import Image, ImageDraw                 # noqa: E402

from config import FFMPEG_EXE                    # noqa: E402
from brand import author                         # noqa: E402
from brand import kit as kit_mod                 # noqa: E402
from brand import overlay as overlay_mod         # noqa: E402

import brand_cast_demo as cast_demo              # noqa: E402
import brand_track_spike as spike                # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_overlay"
KIT_SLUG = "_demo_overlay"

# Corner error against ground truth, in the clip's own pixels. The same bounds
# `brand_mark_demo` holds a forward-only, beat-long track to; a whole-clip track
# in both directions is held to them too, because the trackers are the same.
MAX_TRACK_ERROR = 1.0
MAX_TRACK_WORST = 2.5
# The rendered image's centre against the truth quad's, in pixels. One frame of
# desync on the pan fixture is 360/89 = ~4px, so this is under the wrong frame
# while leaving room for the feather and the grain.
MAX_RENDER_DRIFT = 2.0
# Rendered image region against the truth quad, intersection over union.
MIN_RENDER_IOU = 0.90
TAG_FRAME = 45


# ── Fixtures ────────────────────────────────────────────────────────────────

def _image() -> Image.Image:
    """Flat magenta, so it can be found in a rendered frame by colour alone."""
    img = Image.new("RGBA", (900, 560), (0, 0, 0, 0))
    ImageDraw.Draw(img).rectangle([0, 0, 899, 559], fill=(255, 0, 255, 255))
    return img


def _leaving_plate() -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The spike's panel, sliding right until it is out of the frame."""
    tex = spike._surface_texture()
    bg = spike._background()
    th, tw = tex.shape[:2]
    src = np.array([[0, 0], [tw, 0], [tw, th], [0, th]], np.float32)
    base = np.array([[-160, -100], [160, -100], [160, 100], [-160, 100]], np.float32)
    frames, truth = [], []
    for i in range(spike.FRAMES):
        quad = base + [spike.W / 2 - 200 + 900 * i / (spike.FRAMES - 1), spike.H / 2]
        M = cv2.getPerspectiveTransform(src, quad.astype(np.float32))
        warped = cv2.warpPerspective(tex, M, (spike.W, spike.H))
        mask = cv2.warpPerspective(np.full((th, tw), 255, np.uint8), M, (spike.W, spike.H))
        frame = bg.copy()
        frame[mask > 0] = warped[mask > 0]
        frame = np.clip(frame + np.random.normal(0, 1.6, frame.shape), 0, 255).astype(np.uint8)
        frames.append(frame)
        truth.append(quad)
    return frames, truth


def _with_audio(path: Path) -> None:
    """Mux a tone under a silent fixture, so losing the audio is something to fail on."""
    # The tone is a second SHORTER than the picture, on purpose: a render that
    # lets the audio decide the length (`-shortest` with nothing padding it)
    # loses frames, and the frame-count check then fails. The tesla clip lost
    # one that way; this loses thirty, so nothing can round it away.
    tmp = path.with_name(path.stem + "_a.mp4")
    subprocess.run([FFMPEG_EXE, "-y", "-i", str(path), "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=2", "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", str(tmp)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmp.replace(path)


def build_kit() -> dict[str, list[np.ndarray]]:
    root = kit_mod.BRANDS_DIR / KIT_SLUG
    shutil.rmtree(root, ignore_errors=True)
    (root / "broll").mkdir(parents=True, exist_ok=True)
    (root / "logo").mkdir(parents=True, exist_ok=True)
    truth: dict[str, list[np.ndarray]] = {}
    pan, tilt = spike.synth_plate("pan"), spike.synth_plate("perspective")
    # "cuts" is the pan then the tilt MIRRORED, hard-cut at frame 90. Mirrored
    # because the two plates share one background, and a cut between them
    # changes only the panel — 12% of the frame, which Phase 8's detector
    # rightly reads as motion inside a shot (it wants 40%). A real cut changes
    # the whole picture; a mirror does too, and keeps the truth exact. Lifted by
    # 40 levels as well, because the fixture's background is dark low-contrast
    # blobs and a mirror of it alone changed 0.378 of the frame at 64px — the
    # tesla clip this was built for cut at 0.9+, like any real cut.
    mirrored = ([np.clip(f[:, ::-1].astype(np.int16) + 40, 0, 255).astype(np.uint8) for f in tilt[0]],
                [np.stack([spike.W - q[:, 0], q[:, 1]], axis=1)[[1, 0, 3, 2]] for q in tilt[1]])
    for name, (frames, quads) in (("wall", pan), ("panel", tilt), ("away", _leaving_plate()),
                                  ("cuts", (pan[0] + mirrored[0], pan[1] + mirrored[1]))):
        spike._encode(frames, root / "broll" / f"{name}.mp4")
        truth[name] = quads
    _with_audio(root / "broll" / "wall.mp4")
    _image().save(root / "logo" / "badge.png")
    (root / "brand.json").write_text(json.dumps({
        "name": "Overlay gate", "rights_confirmed": True}, indent=2), encoding="utf-8")
    return truth


def _box(quad: np.ndarray) -> list[float]:
    """The box a person draws ON the panel: inside every edge, never past one.

    Not the bounding box. On the tilting fixture the panel is a trapezoid, and a
    bounding box takes in a sliver of static background past its slanted edge;
    those features disagree with the panel's motion and measured 1.14px mean /
    3.89px worst against 0.28 / 0.69 for a box that stays on the surface. That is
    a real cost a person pays, which is why the page says "keep it on the
    surface", and not a thing for this gate to average away.
    """
    l = max(quad[0, 0], quad[3, 0]); r = min(quad[1, 0], quad[2, 0])
    t = max(quad[0, 1], quad[1, 1]); b = min(quad[2, 1], quad[3, 1])
    return [float(l) / spike.W, float(t) / spike.H, float(r) / spike.W, float(b) / spike.H]


def _frames(path: Path) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    out = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        out.append(f)
    cap.release()
    return out


# ── Checks ──────────────────────────────────────────────────────────────────

def _carried(truth: list[np.ndarray], start: int, box: list[float], frames) -> dict[int, np.ndarray]:
    """Where the drawn box should be on each frame: carried through the panel's own motion.

    The truth for a BOX, not the panel's corners: on the tilting fixture the
    panel at frame 30 is a trapezoid and the box drawn inside it is not, so
    comparing with the panel's corners measures the difference in shape and
    calls it tracking error.
    """
    l, t, r, b = np.array(box, np.float32) * [spike.W, spike.H, spike.W, spike.H]
    drawn = np.array([[l, t], [r, t], [r, b], [l, b]], np.float32).reshape(-1, 1, 2)
    out = {}
    for i in frames:
        H = cv2.getPerspectiveTransform(truth[start].astype(np.float32), truth[i].astype(np.float32))
        out[i] = cv2.perspectiveTransform(drawn, H).reshape(4, 2)
    return out


def _accuracy(seg, truth, start, box, frames, name) -> tuple[list[str], str]:
    want = _carried(truth, start, box, frames)
    errors = []
    for i in frames:
        got = seg.quad_at(i)
        if got is not None:
            errors.append(float(np.linalg.norm(got * [spike.W, spike.H] - want[i], axis=1).mean()))
    if not errors:
        return [f"{name}: no frame was tracked"], ""
    mean, worst = float(np.mean(errors)), float(np.max(errors))
    before = [e for i, e in zip([i for i in frames if seg.quad_at(i) is not None], errors) if i < start]
    line = (f"track {name}: {mean:.2f}px mean, {worst:.2f}px worst"
            + (f", {np.mean(before):.2f}px mean before the box (backwards)" if before else ""))
    if mean > MAX_TRACK_ERROR or worst > MAX_TRACK_WORST:
        return [f"{name}: {mean:.2f}px mean / {worst:.2f}px worst against ground truth "
                f"(limits {MAX_TRACK_ERROR}/{MAX_TRACK_WORST})"], line
    return [], line


def check_accuracy(truth) -> tuple[list[str], list[str], dict]:
    """Two motions, box drawn mid-clip, every frame against ground truth."""
    fails, lines, made = [], [], {}
    for name, start in (("wall", TAG_FRAME), ("panel", 30)):
        quads = truth[name]
        ov = overlay_mod.create(KIT_SLUG, clip=name, image="badge", object_="the panel",
                                placement="fill")
        box = _box(quads[start])
        overlay_mod.tag(ov, box, start, "surface")
        made[name] = ov
        segs = ov.segments()
        if overlay_mod.shots_of(ov) != [[0, len(quads) - 1]]:
            fails.append(f"{name}: a one-shot clip was measured as {overlay_mod.shots_of(ov)}")
        if len(segs) != 1 or not segs[0].usable:
            fails.append(f"{name}: the track was not usable ({segs and segs[0].rejected})")
            continue
        seg = segs[0]
        if seg.first != 0 or seg.last != len(quads) - 1:
            fails.append(f"{name}: tracked frames {seg.first}-{seg.last}, expected the whole "
                         f"clip 0-{len(quads) - 1} — "
                         + ("the backward pass stopped short" if seg.first else
                            "the forward pass stopped short"))
        f, line = _accuracy(seg, quads, start, box, range(len(quads)), name)
        fails += f
        lines.append(line)
    return fails, lines, made


def check_cuts(truth) -> tuple[list[str], list[str], object]:
    """Two shots: each box stays in its own, and two boxes cover the clip.

    The second half of the clip opens with the panel somewhere else, which is
    exactly what a real cut does. A track allowed past the cut would either lose
    its lock (and report a failure that is not one) or, worse, hold onto the new
    shot's panel from the old box's position.
    """
    fails, lines = [], []
    quads = truth["cuts"]
    n = len(quads)
    ov = overlay_mod.create(KIT_SLUG, clip="cuts", image="badge", placement="fill")
    shots = overlay_mod.shots_of(ov)
    if shots != [[0, 89], [90, n - 1]]:
        fails.append(f"the cut at frame 90 was measured as shots {shots}")
        return fails, lines, ov

    box1 = _box(quads[45])
    overlay_mod.tag(ov, box1, 45, "surface")
    seg = ov.segments()[0]
    if seg.last != 89 or seg.lost_after or seg.quad_at(90) is not None:
        fails.append(f"the first shot's track ran to frame {seg.last} (reason {seg.lost_after!r}); "
                     f"it must stop at the cut, frame 89, with nothing to explain")
    if seg.fade(89) != 1.0:
        fails.append(f"the image fades at the cut ({seg.fade(89):.2f}); the cut hides it already")
    cov = ov.coverage().describe(30.0)
    if cov["spans"] != [[0, 89]] or [s["boxed"] for s in cov["shots"]] != [True, False]:
        fails.append(f"one box reports coverage {cov['spans']} / boxed {[s['boxed'] for s in cov['shots']]}")

    box2 = _box(quads[135])
    overlay_mod.tag(ov, box2, 135, "surface")
    segs = ov.segments()
    cov = ov.coverage().describe(30.0)
    if len(segs) != 2 or cov["spans"] != [[0, n - 1]]:
        fails.append(f"two boxes cover {cov['spans']} with {len(segs)} tracks; expected the whole clip")
    else:
        for seg, start, box, frames, label in ((segs[0], 45, box1, range(0, 90), "cuts shot 1"),
                                               (segs[1], 135, box2, range(90, n), "cuts shot 2")):
            f, line = _accuracy(seg, quads, start, box, frames, label)
            fails += f
            lines.append(line)

    # A new box in a shot replaces that shot's box; it never stacks a second.
    overlay_mod.tag(ov, _box(quads[60]), 60, "surface")
    starts = sorted(t["start"] for t in ov.targets)
    if starts != [60, 135]:
        fails.append(f"re-boxing shot 1 left boxes at {starts}; expected [60, 135]")
    overlay_mod.remove_box(ov, [t["start"] for t in ov.targets].index(60))
    if [t["start"] for t in ov.targets] != [135] or ov.coverage().describe(30.0)["spans"] != [[90, n - 1]]:
        fails.append("removing shot 1's box did not leave shot 2 alone")
    overlay_mod.tag(ov, box1, 45, "surface")
    lines.append(f"cuts: shots {shots}; each track stops at the cut, two boxes cover the clip")
    return fails, lines, ov


def check_render(ov, expected: dict[int, np.ndarray], *, audio: bool, label: str):
    """The output is the clip, with the image where the box should be on every frame."""
    fails, lines, stills = [], [], []
    out = overlay_mod.render(ov, preset="veryfast")
    frames = _frames(out)
    n = overlay_mod.shots_of(ov)[-1][1] + 1
    if len(frames) != n:
        fails.append(f"{label}: render has {len(frames)} frames; the clip has {n}")
    if frames and frames[0].shape[:2] != (spike.H, spike.W):
        fails.append(f"{label}: render is {frames[0].shape[1]}x{frames[0].shape[0]}, "
                     f"the clip {spike.W}x{spike.H}")
    probe = subprocess.run([FFMPEG_EXE, "-i", str(out)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace").stderr
    if audio and "Audio:" not in probe:
        fails.append(f"{label}: the render has no audio stream; the clip had one")
    if not audio and "Audio:" in probe:
        fails.append(f"{label}: the render grew an audio stream the clip never had")

    drifts, ious = [], []
    for i, frame in enumerate(frames):
        if i not in expected:
            continue
        b, g, r = frame[..., 0].astype(int), frame[..., 1].astype(int), frame[..., 2].astype(int)
        mask = (r > 190) & (b > 190) & (g < 90)
        if not mask.any():
            fails.append(f"{label} frame {i}: no image found")
            continue
        want = np.zeros(mask.shape, np.uint8)
        cv2.fillConvexPoly(want, expected[i].astype(np.int32), 1)
        ys, xs = np.nonzero(mask)
        tys, txs = np.nonzero(want)
        drifts.append((float(np.linalg.norm([xs.mean() - txs.mean(), ys.mean() - tys.mean()])), i))
        want = want.astype(bool)
        ious.append(float((mask & want).sum() / max(1, (mask | want).sum())))
    if drifts:
        worst, at = max(drifts)
        lines.append(f"render {label}: {len(frames)} frames, image centre "
                     f"{np.mean([d for d, _ in drifts]):.2f}px mean / {worst:.2f}px worst from "
                     f"where the box is, IoU {min(ious):.3f} worst")
        if worst > MAX_RENDER_DRIFT:
            fails.append(f"{label} frame {at}: rendered image {worst:.2f}px from the box "
                         f"(limit {MAX_RENDER_DRIFT}) — a frame of desync is ~4px here")
        if min(ious) < MIN_RENDER_IOU:
            fails.append(f"{label}: rendered image covers the box at IoU {min(ious):.3f} "
                         f"(needs {MIN_RENDER_IOU})")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for i in sorted({0, len(frames) // 2, len(frames) - 1}):
        if 0 <= i < len(frames):
            p = OUT_DIR / f"{label}_{i:03d}.png"
            cv2.imwrite(str(p), frames[i])
            stills.append(p)
    return fails, lines, stills


def check_still_index() -> tuple[list[str], list[str]]:
    """A seeked still asked for frame N is the Nth frame of a sequential read."""
    fails = []
    clip = kit_mod.BRANDS_DIR / KIT_SLUG / "broll" / "cuts.mp4"
    seq = _frames(clip)
    for n in (0, 17, 89, 90, 133, len(seq) - 1):
        frame, shown = overlay_mod.frame_at(clip, n)
        if shown != n or not np.array_equal(frame, seq[n]):
            fails.append(f"still for frame {n} came back as {shown}"
                         + ("" if shown != n else " with different pixels"))
    frame, shown = overlay_mod.frame_at(clip, len(seq) + 20)
    if shown != len(seq) - 1 or not np.array_equal(frame, seq[-1]):
        fails.append(f"a still past the end came back as frame {shown}, not the last one")
    return fails, [f"stills: frames either side of the cut and past the end match a sequential read"]


def check_leaving(truth) -> tuple[list[str], list[str]]:
    """The panel slides out of frame: a span with a reason, and a fade, not a rejection."""
    fails = []
    ov = overlay_mod.create(KIT_SLUG, clip="away", image="badge", object_="the panel")
    overlay_mod.tag(ov, _box(truth["away"][5]), 5, "surface")
    segs = ov.segments()
    if not segs or not segs[0].usable:
        fails.append(f"a panel that leaves the frame was rejected: {segs and segs[0].rejected}")
        return fails, []
    t = segs[0]
    if t.last >= t.shot[1] or not t.lost_after:
        fails.append(f"the track claims to cover the panel after it left (last frame {t.last} "
                     f"of {t.shot[1] + 1}, reason {t.lost_after!r})")
    inside = max(i for i, q in enumerate(truth["away"]) if q[:, 0].max() < spike.W)
    if t.last < inside - 2:
        fails.append(f"the track ended at frame {t.last}; the panel was fully in frame until {inside}")
    if not (t.fade(t.last) < 0.5 and t.fade(t.first + 20) == 1.0 and t.fade(t.last + 1) == 0.0):
        fails.append(f"no fade where the track ends: {t.fade(t.last):.2f} at the last frame")
    if t.first != 0:
        fails.append(f"tracked backwards only to frame {t.first}, expected 0")
    d = t.describe()
    return fails, [f"leaving: covered {d['from_s']}s-{d['to_s']}s of 3.0s (fully in frame to "
                   f"{inside / 30:.2f}s), reason: {t.lost_after[:60]}..."]


def check_refused() -> tuple[list[str], list[str]]:
    fails = []
    ov = overlay_mod.create(KIT_SLUG, clip="wall", image="badge")
    overlay_mod.tag(ov, [0.005, 0.005, 0.03, 0.03], 0, "surface")
    segs = ov.segments()
    t = segs[0] if segs else None
    if t is None or t.usable or "bigger" not in t.rejected:
        fails.append(f"a tiny box was not refused with advice: {t and t.rejected!r}")
    try:
        overlay_mod.render(ov)
        fails.append("rendered an overlay whose only box was refused")
    except overlay_mod.OverlayError as exc:
        if "box" not in str(exc):
            fails.append(f"render refused for the wrong reason: {exc}")
    for bad in ([0.5, 0.5, 0.4, 0.6], [-0.1, 0, 0.5, 0.5]):
        try:
            overlay_mod.tag(ov, bad, 0, "surface")
            fails.append(f"accepted the box {bad}")
        except overlay_mod.OverlayError:
            pass
    try:
        overlay_mod.tag(ov, [0.2, 0.2, 0.6, 0.6], 0, "blob")
        fails.append("accepted the kind 'blob'")
    except overlay_mod.OverlayError:
        pass
    for patch in ({"clip": "badge"}, {"image": "wall"}, {"placement": "under"}, {"blend": "add"}):
        try:
            overlay_mod.update(ov, patch)
            fails.append(f"accepted {patch}")
        except overlay_mod.OverlayError:
            pass
    try:
        overlay_mod.remove_box(ov, 7)
        fails.append("removed a box that does not exist")
    except overlay_mod.OverlayError:
        pass
    return fails, [f"refused: a tiny box ({(t.rejected if t else '')[:48]}...), bad boxes, kinds, names"]


def check_stale(ov) -> tuple[list[str], list[str]]:
    fails = []
    if overlay_mod.state(ov)["url"] is None:
        fails.append("a fresh render is not offered")
    overlay_mod.update(ov, {"placement": "on"})
    s = overlay_mod.state(ov)
    if s["url"] is not None or not s["stale"]:
        fails.append("changing the placement did not stale the render")
    overlay_mod.update(ov, {"placement": "fill"})
    if overlay_mod.state(ov)["url"] is None:
        fails.append("undoing the change did not bring the render back")
    overlay_mod.update(ov, {"offset": [9, -9], "scale": 40})
    if ov.doc["offset"] != [1.5, -1.5] or ov.doc["scale"] != 2.5:
        fails.append(f"a nudge was not held to the mark's bounds: {ov.doc['offset']} x{ov.doc['scale']}")
    overlay_mod.update(ov, {"offset": [0, 0], "scale": 1.0})
    return fails, ["stale: a placement change hides the render, undoing it brings it back"]


def check_new_clip() -> tuple[list[str], list[str]]:
    fails = []
    ov = overlay_mod.create(KIT_SLUG, clip="wall", image="badge")
    overlay_mod.tag(ov, [0.3, 0.3, 0.7, 0.7], 10, "surface")
    overlay_mod.update(ov, {"clip": "panel"})
    if ov.targets or ov.segments() or (ov.dir / overlay_mod.TRACK_FILE).exists():
        fails.append("a new clip kept the old clip's boxes")
    return fails, ["new clip: every box is forgotten"]


def check_reel() -> tuple[list[str], list[str]]:
    clip = kit_mod.BRANDS_DIR / KIT_SLUG / "broll" / "wall.mp4"
    reel = overlay_mod._Forward(clip, 0, 90, 0.5)
    try:
        reel[0], reel[3]
        reel[1]
        return ["the on-demand reel re-decoded backwards instead of refusing"], []
    except IndexError:
        return [], ["reel: reading behind the decoder is refused"]
    finally:
        reel.close()


def check_prompt() -> tuple[list[str], list[str]]:
    """Names only, only when asked, rebuilt from the kit."""
    fails = []
    kit = kit_mod.load(KIT_SLUG)
    notes: list = []
    got = author._overlay_reply({"clip": "nope", "image": "badge", "object": "x" * 200,
                                 "placement": "ON"}, kit, "wall", notes)
    if got != {"clip": "wall", "image": "badge", "object": "x" * author.OVERLAY_OBJECT_CHARS,
               "placement": "on"}:
        fails.append(f"a hostile reply was not rebuilt: {got}")
    if not notes:
        fails.append("an unknown clip was replaced without a note")
    got = author._overlay_reply({"clip": "panel", "image": "ghost", "placement": "under",
                                 "box": [0, 0, 1, 1]}, kit, "", notes := [])
    if got.get("image") != "" or got.get("placement") != "on" or "box" in got:
        fails.append(f"unknown image, placement or a box got through: {got}")

    captured: dict = {}
    real = author._ask

    def stub(messages, temp, service, call=None):
        captured["system"] = messages[0]["content"]
        return json.dumps(captured["reply"])

    from brand import formats as formats_mod
    formats = formats_mod.list_formats()
    author._ask = stub
    try:
        captured["reply"] = {"overlay": {"clip": "wall", "image": "badge", "object": "the panel"}}
        sheet, _ = author.write_brief("put the badge on the panel", None, kit=kit,
                                      formats=formats, overlay=True)
        if sheet.get("overlay", {}).get("clip") != "wall" or sheet.get("brand") != KIT_SLUG:
            fails.append(f"an overlay reply did not come back as one: {sheet}")
        if "A DIFFERENT KIND OF REQUEST" not in captured["system"]:
            fails.append("the overlay section is missing from the prompt")
        try:
            sheet, _ = author.write_brief("put the badge on the panel", None, kit=kit,
                                          formats=formats, overlay=False)
            if "overlay" in sheet:
                fails.append("an overlay came back to a caller that did not ask for one")
        except author.AuthorError:
            pass                                       # no copy in the reply: refused, fine
        if "A DIFFERENT KIND OF REQUEST" in captured["system"]:
            fails.append("the overlay section is in a prompt that did not ask for it")
        try:
            author.write_brief("put the badge on the panel", formats[0], kit=kit, overlay=True)
        except author.AuthorError:
            pass
        if "A DIFFERENT KIND OF REQUEST" in captured["system"]:
            fails.append("the overlay section is offered with a format the person picked")
    finally:
        author._ask = real
    return fails, ["prompt: offered only when asked, names rebuilt from the kit, no box"]




def review_page(lines: list[str], stills: list[Path], videos: list[Path]) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tags = []
    for video in videos:
        name = f"{video.parent.name}.mp4"
        shutil.copy(video, OUT_DIR / name)
        tags.append(f'<video src="{name}" controls loop></video>')
    imgs = "".join(f'<figure><img src="{p.name}"><figcaption>{p.stem}</figcaption></figure>'
                   for p in stills)
    page = OUT_DIR / "review.html"
    page.write_text(f"""<!doctype html><meta charset="utf-8"><title>Overlay gate</title>
<style>{cast_demo.REVIEW_CSS} figure{{display:inline-block;margin:6px}} img,video{{max-width:420px;margin:4px}}</style>
<h1>Overlay gate</h1>
<p>The magenta should cover the box drawn on the textured panel in every frame. The
first video plays with a tone under it; the second cuts at 3s, and the magenta
should jump with the panel rather than sliding across the cut.</p>
{''.join(tags)}
<div>{imgs}</div>
<pre>{chr(10).join(lines)}</pre>""", encoding="utf-8")
    return page


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave _demo_overlay in assets/brands for a walkthrough")
    args = ap.parse_args()

    fails: list[str] = []
    lines: list[str] = []
    stills: list[Path] = []
    videos: list[Path] = []
    try:
        truth = build_kit()
        f, l, by_clip = check_accuracy(truth)
        fails += f; lines += l
        wall = by_clip.get("wall")
        if wall is not None and wall.segments():
            seg = wall.segments()[0]
            expected = _carried(truth["wall"], TAG_FRAME, _box(truth["wall"][TAG_FRAME]), range(90))
            f, l, s = check_render(wall, expected, audio=True, label="wall")
            fails += f; lines += l; stills += s
            videos.append(wall.dir / overlay_mod.RESULT_FILE)
            f, l = check_stale(wall)
            fails += f; lines += l
            del seg
        f, l, cuts = check_cuts(truth)
        fails += f; lines += l
        if not f:
            q = truth["cuts"]
            expected = {**_carried(q, 45, _box(q[45]), range(0, 90)),
                        **_carried(q, 135, _box(q[135]), range(90, len(q)))}
            f, l, s = check_render(cuts, expected, audio=False, label="cuts")
            fails += f; lines += l; stills += s
            videos.append(cuts.dir / overlay_mod.RESULT_FILE)
        for check in (check_still_index, check_refused, check_new_clip, check_reel, check_prompt):
            f, l = check()
            fails += f; lines += l
        f, l = check_leaving(truth)
        fails += f; lines += l

        page = review_page(lines, stills, [v for v in videos if v.exists()])
        fails += cast_demo.check_page_media(page)
    finally:
        if not args.keep_kit:
            shutil.rmtree(kit_mod.BRANDS_DIR / KIT_SLUG, ignore_errors=True)

    # Console output here must be ASCII (CLAUDE.md), and the reasons carry dashes.
    def say(text: str) -> None:
        print(text.replace("—", "-").encode("ascii", "replace").decode("ascii"))

    for line in lines:
        say(line)
    if fails:
        say(f"\nFAIL: {len(fails)} problem(s)")
        for line in fails:
            say(f"  - {line}")
        return 1
    print(f"\nOK: every overlay check passes. Review: {OUT_DIR / 'review.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
