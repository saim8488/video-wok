"""
Shared 9:16 stage geometry. Every Fuse Manim scene imports this first.

Manim's world units are NOT derived from the pixel dimensions, and not from
each other: setting pixel_width/pixel_height to 1080x1920 leaves frame_width /
frame_height at the 16:9 default of 14.222 x 8, and the render comes out
horizontally squashed. Both must be set explicitly, and their ratio must equal
the pixel aspect or the output is anamorphic.

Fixing world units HERE rather than per-scene has a payoff for the harness:
pixel size stays a pure CLI concern, so a 270x480 preview uses exactly the same
coordinates as the 1080x1920 final. A layout verified at preview size is the
layout that ships, which is what makes fast iteration honest.
"""
from manim import config

# 8.0 wide makes the vertical frame exactly as wide as the stock 16:9 frame was
# tall, which keeps Manim's default font sizes and mobject scales in the range
# they were tuned for. 8 / 14.2222 == 0.5625 == 9:16.
FRAME_WIDTH = 8.0
FRAME_HEIGHT = 14.222222222222221

config.frame_width = FRAME_WIDTH
config.frame_height = FRAME_HEIGHT

# ── Safe area ────────────────────────────────────────────────────────────────
# Two things eat the frame that Manim knows nothing about:
#   - Platform chrome (TikTok/Reels UI) over roughly the top 8% and bottom 15%.
#   - Fuse's own burned-in captions, which caption_service places at ~82% height
#     in its default "bottom" position — about y = -4.55 in world units.
# Templates lay out inside these bounds so nothing important renders under
# either. CONTENT_BOTTOM leaves a margin above the caption band rather than
# butting against it.
TOP_EDGE = FRAME_HEIGHT / 2          # +7.111
BOTTOM_EDGE = -FRAME_HEIGHT / 2      # -7.111
LEFT_EDGE = -FRAME_WIDTH / 2         # -4.0
RIGHT_EDGE = FRAME_WIDTH / 2         # +4.0

CONTENT_TOP = TOP_EDGE - 1.2         # +5.911 — clear of platform chrome
CONTENT_BOTTOM = -4.0                # clear of the caption band at -4.55
CONTENT_LEFT = LEFT_EDGE + 0.5
CONTENT_RIGHT = RIGHT_EDGE - 0.5

CONTENT_WIDTH = CONTENT_RIGHT - CONTENT_LEFT      # 7.0
CONTENT_HEIGHT = CONTENT_TOP - CONTENT_BOTTOM     # 9.911
