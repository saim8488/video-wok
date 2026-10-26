"""Render every brand template to one contact sheet — the Spike 1 review artifact.

Run it, open one PNG, judge the look. That is the whole point: the aesthetic
question gets settled before a schema, a model or an interface is built on top
of these templates, when redirecting is still free.

A template that raises becomes a red cell with its error printed on it. It
never aborts the run — the same rule `manim_gallery.py` follows, because a
gallery that dies on template 3 tells you nothing about templates 4 to 10.

    .venv\\python.exe backend\\scripts\\brand_gallery.py
    .venv\\python.exe backend\\scripts\\brand_gallery.py --ratio all
    .venv\\python.exe backend\\scripts\\brand_gallery.py --motion
"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw            # noqa: E402

from brand import canvas as canvas_mod      # noqa: E402
from brand import draw, lint, palette, render, templates  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_gallery"

# Sample content is `templates.CATALOG`'s own `example` block, not a copy of it
# kept here. The brief form shows the same strings as placeholder text, and two
# sets would drift — a placeholder promising copy the gallery never rendered is
# exactly the thing this script exists to catch. Realistically awkward rather
# than convenient is the rule there: long words, real punctuation, a stat that
# needs counting, copy that has to wrap.
SAMPLES: dict[str, dict] = {t["id"]: t.get("example", {}) for t in templates.CATALOG}

BEAT_SECONDS = 3.0
# Sampled at 78% through the beat: late enough that every staggered element has
# arrived, early enough that a template holding a final pose still shows motion
# it applied on the way in.
SAMPLE_AT = BEAT_SECONDS * 0.78


def _build(template_id: str, cvs, pal, backdrop=None):
    spec = dict(SAMPLES.get(template_id, {}))
    cls = templates.get(template_id)
    return cls(spec=spec, canvas=cvs, duration=BEAT_SECONDS, palette=pal, backdrop=backdrop)


# Stand-in "product shots" so the colour system can be judged without a real
# client's assets. These exist ONLY for the gallery — nothing in the pipeline
# synthesises imagery, and the palette these produce is derived exactly the way
# a palette from an uploaded photograph would be.
_SWATCH_HUES = [
    ((196, 62, 42), (86, 22, 18)),      # terracotta
    ((44, 122, 156), (14, 44, 66)),     # teal
    ((228, 176, 62), (74, 52, 14)),     # amber
    ((92, 142, 88), (24, 46, 30)),      # olive
    ((178, 74, 142), (58, 20, 48)),     # magenta
]


def _swatch(index: int, size: int = 320) -> Image.Image:
    """A plausible product-shot stand-in: a lit object against a ground."""
    top, bottom = _SWATCH_HUES[index % len(_SWATCH_HUES)]
    img = draw.linear_gradient((size, size), bottom + (255,), top + (255,)).convert("RGBA")
    d = ImageDraw.Draw(img)
    pad = size // 5
    d.ellipse((pad, pad, size - pad, size - pad),
              fill=tuple(min(255, c + 40) for c in top) + (255,))
    return img


def _brand_palette(index: int):
    return palette.from_image(_swatch(index))


def _lint(tpl, cvs) -> list[str]:
    """Mechanical checks — fit, safe area, contrast, collision."""
    return [str(i) for i in lint.check_layout(tpl, cvs)]


def _error_cell(size, template_id, message):
    img = Image.new("RGB", size, (58, 14, 14))
    d = ImageDraw.Draw(img)
    font = draw.load_font(max(12, size[0] // 18), "bold")
    d.text((12, 12), template_id, font=font, fill=(255, 140, 140))
    small = draw.load_font(max(9, size[0] // 30), "regular")
    for i, line in enumerate(message.split("\n")[:8]):
        d.text((12, 12 + font.size + 8 + i * (small.size + 3)), line[:60], font=small, fill=(240, 190, 190))
    return img


def contact_sheet(ratio: str, cell_w: int = 300, columns: int = 5, branded: bool = False) -> Path:
    cvs = canvas_mod.get(ratio)
    cell_h = round(cell_w * cvs.height / cvs.width)
    label_h = 34

    ids = [t["id"] for t in templates.CATALOG]
    rows = (len(ids) + columns - 1) // columns
    pad = 16
    sheet = Image.new("RGB",
                      (columns * cell_w + pad * (columns + 1),
                       rows * (cell_h + label_h) + pad * (rows + 1)),
                      (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    label_font = draw.load_font(15, "bold")
    note_font = draw.load_font(12, "regular")

    failures, warnings = 0, 0
    for i, tid in enumerate(ids):
        col, row = i % columns, i // columns
        x = pad + col * (cell_w + pad)
        y = pad + row * (cell_h + label_h + pad)
        try:
            pal = _brand_palette(i) if branded else palette.default()
            tpl = _build(tid, cvs, pal)
            problems = _lint(tpl, cvs)
            warnings += len(problems)
            cell = render.still(tpl, SAMPLE_AT).convert("RGB").resize((cell_w, cell_h), Image.LANCZOS)
            note = "; ".join(problems)[:70]
        except Exception:
            failures += 1
            cell = _error_cell((cell_w, cell_h), tid, traceback.format_exc(limit=2))
            note = "RENDER FAILED"
            print(f"  FAIL {tid}\n{traceback.format_exc()}")

        sheet.paste(cell, (x, y))
        d.text((x, y + cell_h + 7), tid, font=label_font, fill=(235, 238, 242))
        if note:
            d.text((x, y + cell_h + 7 + 17), note, font=note_font, fill=(255, 170, 120))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    suffix = "_brand" if branded else ""
    out = OUT_DIR / f"gallery_{ratio.replace(':', 'x')}{suffix}.png"
    sheet.save(out)
    print(f"  {ratio:5s}{suffix:6s} -> {out.name}   ({len(ids)} templates, {failures} failed, {warnings} lint notes)")
    return out


def motion_clips(ratio: str, which: list[str] | None = None, branded: bool = True) -> list[Path]:
    """Short MP4s — a contact sheet cannot show whether the motion reads."""
    cvs = canvas_mod.get(ratio)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ids = which or [t["id"] for t in templates.CATALOG]
    out_paths = []
    for i, tid in enumerate(ids):
        path = OUT_DIR / f"{tid}_{ratio.replace(':', 'x')}.mp4"
        try:
            pal = _brand_palette(i) if branded else palette.default()
            tpl = _build(tid, cvs, pal)
            render.render_beat(tpl, cvs, BEAT_SECONDS, path, preset="veryfast")
            out_paths.append(path)
            print(f"  ok {tid:18s} -> {path.name}")
        except Exception as exc:
            print(f"  FAIL {tid:18s} {type(exc).__name__}: {exc}")
    return out_paths


REVIEW_CSS = """
:root{--bg:#0b0c0e;--surface:#141619;--line:#23262b;--fg:#eef1f5;--muted:#8b93a0;--accent:#e8eaed}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
     font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif;padding:48px 40px 80px}
h1{font-size:26px;letter-spacing:-.02em;margin:0 0 6px}
p.sub{color:var(--muted);margin:0 0 34px;max-width:70ch}
h2{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);
   margin:44px 0 16px;padding-bottom:9px;border-bottom:1px solid var(--line)}
.sheets{display:flex;flex-direction:column;gap:26px}
.sheet img{width:100%;border:1px solid var(--line);border-radius:10px;display:block}
.sheet span{display:block;color:var(--muted);font-size:12.5px;margin-top:8px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:20px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.card video{width:100%;display:block;background:#000}
.card .name{padding:9px 12px 11px;font-size:13px;color:var(--fg);border-top:1px solid var(--line)}
.note{background:var(--surface);border:1px solid var(--line);border-left:2px solid var(--accent);
      border-radius:8px;padding:14px 18px;margin:14px 0;color:var(--muted);font-size:14px}
.note b{color:var(--fg);font-weight:600}
"""


def review_page(ratios: list[str], clip_ratio: str) -> Path:
    """One local HTML page holding every artifact from this spike.

    Not the product UI and not a preview of it — just a decent way to look at
    thirty outputs without hunting through a folder.
    """
    clips = sorted(OUT_DIR.glob(f"*_{clip_ratio.replace(':', 'x')}.mp4"))
    sheets = "".join(
        f'<div class="sheet"><img src="gallery_{r.replace(":", "x")}_brand.png" alt="{r}">'
        f'<span>{r} &mdash; sampled palettes</span></div>'
        f'<div class="sheet"><img src="gallery_{r.replace(":", "x")}.png" alt="{r} neutral">'
        f'<span>{r} &mdash; neutral palette</span></div>'
        for r in ratios
    )
    cards = "".join(
        f'<div class="card"><video src="{c.name}" autoplay loop muted playsinline></video>'
        f'<div class="name">{c.stem.rsplit("_", 1)[0]}</div></div>'
        for c in clips
    )
    html = f"""<!doctype html><meta charset="utf-8"><title>Brand templates &mdash; Spike 1</title>
<style>{REVIEW_CSS}</style>
<h1>Brand templates &mdash; Spike 1</h1>
<p class="sub">Ten templates, four aspect ratios, drawn with Pillow and encoded by ffmpeg.
The only question this artifact exists to answer is whether the look is right.
Nothing is built on top of these yet.</p>
<div class="note"><b>Type is Arial Black</b> &mdash; the only face in assets/fonts.
Dropping a proper grotesque in is the single largest visual upgrade available and costs nothing.</div>
<div class="note"><b>No client assets.</b> Backdrops and product images are absent, so
product_callout shows its empty-state ring. Colour is sampled from synthetic swatches
the same way it would be sampled from a real uploaded photograph.</div>
<h2>Motion &mdash; {clip_ratio}, {BEAT_SECONDS}s each</h2>
<div class="grid">{cards}</div>
<h2>Every template, every ratio</h2>
<div class="sheets">{sheets}</div>
"""
    out = OUT_DIR / "review.html"
    out.write_text(html, encoding="utf-8")
    print(f"\n  review page -> {out}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Brand template gallery")
    ap.add_argument("--ratio", default="9:16", help="9:16 | 4:5 | 1:1 | 16:9 | all")
    ap.add_argument("--motion", action="store_true", help="also render MP4 clips")
    ap.add_argument("--only", nargs="*", help="limit to these template ids")
    args = ap.parse_args()

    ratios = canvas_mod.names() if args.ratio == "all" else [args.ratio]

    print("Contact sheets")
    for r in ratios:
        contact_sheet(r)
        contact_sheet(r, branded=True)

    if args.motion:
        print("\nMotion clips")
        for r in ratios:
            motion_clips(r, args.only)
        review_page(ratios, ratios[0])

    print(f"\nOutput: {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
