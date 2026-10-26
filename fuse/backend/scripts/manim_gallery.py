"""
Render every beat template with a sample spec and tile the results into one PNG.

    ..\\.venv\\python.exe scripts/manim_gallery.py
    ..\\.venv\\python.exe scripts/manim_gallery.py --only PlotBeat,CodeBeat --full

The whole library in a single image is the regression check: a layout change, a
font fallback, a Manim upgrade, or an overflowing label shows up at a glance
instead of one template at a time. A template that fails to render becomes a
labelled red cell rather than aborting the run, so one broken template never
hides the state of the other eight.

Sample specs live here rather than in the library so they can be as awkward as
real content — long labels, a function with a pole, code that overflows.
"""
import argparse
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).parent))

from manim_preview import extract_frames  # noqa: E402  (shares the frame grabber)

# Deliberately awkward: labels near the width limit, a function whose natural
# range would escape a guessed y_range, and a diagram with enough nodes to force
# fitting. If the gallery looks right with these, ordinary content is safe.
SAMPLE_SPECS = {
    "AmbientBeat": {"duration": 4.0, "variant": 0},
    "AmbientBeat2": {"duration": 4.0, "variant": 1},
    "AmbientBeat3": {"duration": 4.0, "variant": 2},
    "FormulaBeat": {
        "duration": 4.0,
        "title": "The limit",
        "formula": r"e = \lim_{n \to \infty}\left(1 + \frac{1}{n}\right)^{n}",
        "caption": "n compoundings per year",
        "emphasise": True,
    },
    "FormulaTransformBeat": {
        "duration": 5.0,
        "title": "Rearranging",
        "from": r"e^{i\theta} = \cos\theta + i\sin\theta",
        "to": r"e^{i\pi} + 1 = 0",
    },
    "PlotBeat": {
        "duration": 4.5,
        "title": "Exponential growth",
        "expression": "exp(x) - 1",
        "x_range": [-2, 3],
        "label": r"f(x) = e^{x} - 1",
    },
    "NumberLineBeat": {
        "duration": 4.0,
        "title": "Converging",
        "x_range": [0, 4],
        "from": 0,
        "to": 2.718,
        "marks": [1, 2, 2.5],
    },
    "CodeBeat": {
        "duration": 5.0,
        "title": "In code",
        "language": "python",
        "code": "def estimate_e(n):\n    total = 1.0\n    term = 1.0\n    for k in range(1, n):\n        term /= k\n        total += term\n    return total",
        "highlight_line": 5,
    },
    "DiagramBeat": {
        "duration": 5.0,
        "title": "The pipeline",
        "nodes": ["Tokenise input", "Build the parse tree", "Emit bytecode", "Execute"],
    },
    "BarChartBeat": {
        "duration": 4.0,
        "title": "Growth after 10 steps",
        "values": [2.0, 2.59, 2.70, 2.718],
        "names": ["n=1", "n=10", "n=100", "limit"],
    },
    "NumberGridBeat": {
        "duration": 5.0,
        "title": "Coprime to 6",
        "count": 30,
        "columns": 6,
        "highlight": [1, 5, 7, 11, 13, 17, 19, 23, 25, 29],
        "label": r"n \equiv 1 \text{ or } 5 \pmod 6",
    },
    "AreaUnderCurveBeat": {
        "duration": 5.5,
        "title": "The integral",
        "expression": "sin(x) + 1.5",
        "x_range": [0, 6],
        "area_range": [1, 5],
        "riemann": 12,
        "label": r"\int_1^5 f(x)\,dx",
    },
    "GridTransformBeat": {
        "duration": 5.0,
        "title": "A shear",
        "matrix": [[1, 1], [0, 1]],
        "label": r"\begin{bmatrix} 1 & 1 \\ 0 & 1 \end{bmatrix}",
    },
    "UnitCircleBeat": {
        "duration": 4.5,
        "title": "Sine and cosine",
        "angle": 55,
        "angle_label": r"\theta",
    },
    "PolygonBeat": {
        "duration": 4.5,
        "title": "A right triangle",
        "vertices": [[0, 0], [4, 0], [0, 3]],
        "side_labels": ["a", "c", "b"],
    },
    "GraphBeat": {
        "duration": 5.0,
        "title": "A binary tree",
        "nodes": ["1", "2", "3", "4", "5", "6"],
        "edges": [[0, 1], [0, 2], [1, 3], [1, 4], [2, 5]],
        "layout": "tree",
    },
    "ConvergenceBeat": {
        "duration": 5.0,
        "title": "Closing in",
        "values": [1, 1.5, 1.75, 1.875, 1.9375],
        "limit": 2,
        "limit_label": "2",
    },
    "VennBeat": {
        "duration": 4.5,
        "title": "Divisible by 2 or 3",
        "sets": ["mult of 2", "mult of 3"],
        "caption": "both: multiples of 6",
    },
    "MatrixBeat": {
        "duration": 4.5,
        "title": "The system",
        "matrix": [["2", "1", "5"], ["1", "3", "10"]],
        "highlight_column": 3,
        "label": r"Ax = b",
    },
    "TimelineBeat": {
        "duration": 6.0,
        "title": "Euclid's algorithm",
        "steps": ["divide a by b", "keep the remainder", "swap and repeat",
                  "stop at zero"],
        "marks": ["1", "2", "3", "4"],
    },
    "ComparisonBeat": {
        "duration": 5.0,
        "title": "Two ways to sort",
        "left": {"heading": "Compare every pair", "body": r"O(n^2)", "math": True},
        "right": {"heading": "Divide and conquer", "body": r"O(n \log n)", "math": True},
    },
}


def failure_cell(name: str, message: str, size):
    """A red placeholder so a broken template is visible, not missing."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", size, (60, 16, 16))
    draw = ImageDraw.Draw(img)
    draw.text((6, 6), f"{name}\nFAILED", fill=(255, 170, 170))
    words, line, y = message.split(), "", 46
    for word in words:
        if len(line) + len(word) > 34:
            draw.text((6, y), line, fill=(230, 180, 180))
            y, line = y + 12, ""
            if y > size[1] - 14:
                break
        line += word + " "
    if line and y <= size[1] - 14:
        draw.text((6, y), line, fill=(230, 180, 180))
    return img


def grid(cells, columns: int, out_path: Path):
    from PIL import Image, ImageDraw

    label_h = 18
    cell_w = max(c[1].width for c in cells)
    cell_h = max(c[1].height for c in cells)
    rows = (len(cells) + columns - 1) // columns
    gap = 8

    sheet = Image.new(
        "RGB",
        (columns * cell_w + (columns - 1) * gap,
         rows * (cell_h + label_h) + (rows - 1) * gap),
        (20, 20, 20),
    )
    draw = ImageDraw.Draw(sheet)
    for i, (name, img) in enumerate(cells):
        col, row = i % columns, i // columns
        x = col * (cell_w + gap)
        y = row * (cell_h + label_h + gap)
        draw.text((x + 4, y + 4), name, fill=(220, 220, 220))
        sheet.paste(img, (x, y + label_h))
    sheet.save(out_path)
    return sheet.size


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default=None,
                        help="comma-separated template names")
    parser.add_argument("--full", action="store_true",
                        help="render at 1080x1920 instead of the preview size")
    parser.add_argument("--columns", type=int, default=3)
    parser.add_argument("--out", default=str(BACKEND_DIR / "outputs" / "_gallery"))
    parser.add_argument("--at", type=float, default=0.85,
                        help="fraction through each beat to sample the frame")
    args = parser.parse_args()

    from config import VIDEO_HEIGHT, VIDEO_WIDTH
    from services import manim_service

    names = ([n.strip() for n in args.only.split(",")] if args.only
             else list(SAMPLE_SPECS))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    w, h = ((VIDEO_WIDTH, VIDEO_HEIGHT) if args.full
            else (manim_service.PREVIEW_WIDTH, manim_service.PREVIEW_HEIGHT))
    scene_file = BACKEND_DIR / "manim_scenes" / "templates.py"

    cells, failures, total_time = [], [], 0.0
    for name in names:
        spec = SAMPLE_SPECS.get(name)
        if spec is None:
            print(f"  ? {name}: no sample spec")
            continue
        t0 = time.time()
        # AmbientBeat2/3 are the same scene with a different variant — the sheet
        # shows all three motifs, since the fallback must never repeat visibly.
        scene_name = name.rstrip("23") if name.startswith("AmbientBeat") else name
        try:
            result = manim_service.render_file(
                scene_file, scene_name, out_dir / "media", spec=spec,
                width=w, height=h, timeout=600,
            )
            meta = manim_service.probe_video(result["path"])
            # Sample late in the beat, when everything has been drawn.
            frames = extract_frames(result["path"], 1) if meta["frames"] <= 1 else None
            if frames is None:
                all_frames = extract_frames(result["path"], 20)
                pick = min(int(len(all_frames) * args.at), len(all_frames) - 1)
                frames = [all_frames[pick]]
            cells.append((f"{name}  {meta['duration']}s / {result['seconds']}s",
                          frames[0][1].convert("RGB")))
            total_time += result["seconds"]
            drift = meta["duration"] - spec["duration"]
            print(f"  OK   {name:<22} {result['seconds']:>5.1f}s render, "
                  f"{meta['duration']:>5.2f}s video (spec {spec['duration']}s, "
                  f"drift {drift:+.2f}s)")
        except Exception as e:  # noqa: BLE001 — one bad template must not end the run
            message = str(e).replace("\n", " ")[-300:]
            print(f"  FAIL {name:<22} {message[:110]}")
            failures.append(name)
            cells.append((f"{name} FAILED", failure_cell(name, message, (w, h))))

    if not cells:
        print("Nothing rendered.")
        sys.exit(1)

    sheet_path = out_dir / ("gallery_full.png" if args.full else "gallery.png")
    size = grid(cells, args.columns, sheet_path)
    print(f"\n  {len(cells) - len(failures)}/{len(cells)} rendered in {total_time:.1f}s")
    print(f"  sheet: {sheet_path}  ({size[0]}x{size[1]})")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
