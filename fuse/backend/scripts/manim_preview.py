"""
Render one Manim scene and lay its frames out as a single contact-sheet PNG.

    ..\\.venv\\python.exe scripts/manim_preview.py manim_scenes/smoke.py SmokeText
    ..\\.venv\\python.exe scripts/manim_preview.py <file> <Scene> --frames 8 --full

Why a contact sheet: a render that exits 0 at the right resolution and duration
can still be visually broken — the zoompan bug in SYSTEM.md passed exactly those
checks. Sampling frames across the timeline into one image makes "did this
actually animate, and is anything off-frame" a single look instead of a guess.

Previews render at 270x480 by default. World units are fixed in vertical.py, so
the layout is identical to the 1080x1920 final at 1/16th the pixels — verifying
at preview size is not an approximation. Pass --full when colour or fine detail
is what's in question.

The overlaid guide lines are the safe area: content must stay between them, and
must never cross the caption band, because compose burns captions over this.
"""
import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND_DIR))


def extract_frames(video_path: Path, count: int):
    """`count` frames evenly spaced across the video, as PIL images."""
    import av

    with av.open(str(video_path)) as container:
        stream = container.streams.video[0]
        frames = [f.to_image() for f in container.decode(stream)]

    if not frames:
        raise RuntimeError(f"No decodable frames in {video_path}")
    if len(frames) <= count:
        return list(enumerate(frames))
    # Include the first and last frame — the ends are where scenes go wrong
    # (nothing drawn yet, or everything already faded out).
    step = (len(frames) - 1) / (count - 1)
    idx = [round(i * step) for i in range(count)]
    return [(i, frames[i]) for i in idx]


def draw_guides(img, draw):
    """Safe-area and caption-band lines, in fractions of frame height.

    Derived from manim_scenes/vertical.py: CONTENT_TOP is 8.4% down,
    CONTENT_BOTTOM 78.1%, and caption_service's default bottom position puts the
    caption baseline at ~82%.
    """
    w, h = img.size
    guides = [
        (0.084, (80, 160, 255), "safe top"),
        (0.781, (80, 160, 255), "safe bottom"),
        (0.820, (255, 90, 90), "captions"),
    ]
    for frac, colour, _ in guides:
        y = int(h * frac)
        draw.line([(0, y), (w, y)], fill=colour, width=1)


def contact_sheet(frames, fps: float, out_path: Path, guides: bool = True):
    from PIL import Image, ImageDraw

    label_h = 16
    thumbs = []
    for index, frame in frames:
        img = frame.convert("RGB")
        draw = ImageDraw.Draw(img)
        if guides:
            draw_guides(img, draw)
        canvas = Image.new("RGB", (img.width, img.height + label_h), (24, 24, 24))
        canvas.paste(img, (0, label_h))
        d = ImageDraw.Draw(canvas)
        d.text((3, 3), f"{index / fps:.2f}s  #{index}", fill=(210, 210, 210))
        thumbs.append(canvas)

    gap = 6
    sheet = Image.new(
        "RGB",
        (sum(t.width for t in thumbs) + gap * (len(thumbs) - 1), thumbs[0].height),
        (24, 24, 24),
    )
    x = 0
    for t in thumbs:
        sheet.paste(t, (x, 0))
        x += t.width + gap
    sheet.save(out_path)
    return sheet.size


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scene_file")
    parser.add_argument("scene_name")
    parser.add_argument("--frames", type=int, default=6, help="frames on the sheet")
    parser.add_argument("--full", action="store_true",
                        help="render at 1080x1920 instead of the 270x480 preview")
    parser.add_argument("--out", default=None, help="output dir (default: a temp dir)")
    parser.add_argument("--no-guides", action="store_true",
                        help="omit the safe-area overlay")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    from config import VIDEO_HEIGHT, VIDEO_WIDTH
    from services import manim_service

    if args.out:
        out_dir = Path(args.out)
    else:
        import tempfile
        out_dir = Path(tempfile.mkdtemp(prefix="fuse_manim_preview_"))
    out_dir.mkdir(parents=True, exist_ok=True)

    w, h = ((VIDEO_WIDTH, VIDEO_HEIGHT) if args.full
            else (manim_service.PREVIEW_WIDTH, manim_service.PREVIEW_HEIGHT))

    scene_file = Path(args.scene_file)
    if not scene_file.is_absolute():
        scene_file = (BACKEND_DIR / scene_file).resolve()

    print(f"Rendering {args.scene_name} from {scene_file.name} at {w}x{h}...")
    try:
        result = manim_service.render_file(
            scene_file, args.scene_name, out_dir / "media",
            width=w, height=h, fps=manim_service.RENDER_FPS, timeout=args.timeout,
        )
    except RuntimeError as e:
        print(f"\nRENDER FAILED\n{e}")
        sys.exit(1)

    meta = manim_service.probe_video(result["path"])
    print(f"  {result['seconds']}s to render {meta['duration']}s "
          f"({meta['duration'] / max(result['seconds'], 0.01):.2f}x realtime)")
    print(f"  {meta['width']}x{meta['height']} @ {meta['fps']}fps, {meta['frames']} frames")
    if meta["width"] / meta["height"] != 0.5625:
        print("  WARNING: output is not 9:16")

    frames = extract_frames(result["path"], args.frames)
    sheet_path = out_dir / f"{args.scene_name}_sheet.png"
    size = contact_sheet(frames, meta["fps"] or 30, sheet_path, guides=not args.no_guides)

    print(f"\n  video: {result['path']}")
    print(f"  sheet: {sheet_path}  ({size[0]}x{size[1]})")


if __name__ == "__main__":
    main()
