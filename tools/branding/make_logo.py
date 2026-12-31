# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The PRAYOGA wordmark: the earlier logo with its wordmark replaced by "PRAYOGA" in Cinzel (SIL Open Font
License 1.1; see THIRD_PARTY_NOTICES.md), a blue -> purple -> gold sweep ("sweep", the logo in use) or a two-tone
variant (not used). Kept to show how logo.png was made.

    python tools/branding/make_logo.py <old logo 1024 px> <Cinzel variable font .ttf> <output folder>

Then python tools/branding/make_icons.py <output folder>/logo_sweep.png writes every size and icon.
"""
import sys, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
src, font_path, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
im = Image.open(src).convert("RGB")
a = np.array(im)
bg = np.array([254, 254, 254], dtype=np.uint8)
a[722:823, 95:935] = bg          # old wordmark
a[815:845, 745:885] = bg         # tail of the Q (stops above the flourish)
base = Image.fromarray(a)

def render(variant):
    W, H = base.size
    f = ImageFont.truetype(font_path, 126)
    try: f.set_variation_by_axes([720])
    except Exception: pass
    text = "PRAYOGA"
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    x = (W - (r - l)) // 2 - l; capTop, capBot = 728, 816
    y = capTop - t + ((capBot - capTop) - (b - t)) // 2
    track = 6
    widths = [d.textlength(ch, font=f) for ch in text]
    total = sum(widths) + track * (len(text) - 1)
    x = (W - total) / 2 - l
    starts = []
    cx = x
    for ch, w in zip(text, widths):
        starts.append(cx); d.text((cx, y), ch, font=f, fill=255); cx += w + track
    bbox = mask.getbbox(); print(variant, "text bbox", bbox)
    blue, purple, gold = np.array([35, 57, 128]), np.array([126, 45, 124]), np.array([200, 126, 52])
    grad = np.zeros((H, W, 3))
    x0, x1 = bbox[0], bbox[2]
    xs = np.clip((np.arange(W) - x0) / (x1 - x0), 0, 1)
    if variant == "twotone":
        # blue->purple up to the last letter, the last A in gold
        lastA = int(starts[-1]) - 6
        sx = np.clip((np.arange(W) - x0) / (lastA - x0), 0, 1)
        col = blue[None] * (1 - sx[:, None]) + purple[None] * sx[:, None]
        col[np.arange(W) >= lastA + 4] = gold
    else:
        # one sweep blue -> purple -> gold
        c1 = np.clip(xs * 2, 0, 1)[:, None]; c2 = np.clip(xs * 2 - 1, 0, 1)[:, None]
        col = np.where(xs[:, None] < 0.5, blue * (1 - c1) + purple * c1, purple * (1 - c2) + gold * c2)
    grad[:] = col[None]
    m = np.asarray(mask.filter(ImageFilter.GaussianBlur(0.6))).astype(float)[..., None] / 255
    outa = np.asarray(base).astype(float) * (1 - m) + grad * m
    out = Image.fromarray(outa.clip(0, 255).astype(np.uint8))
    out.save(f"{out_dir}/logo_{variant}.png")
    out.resize((256, 256), Image.LANCZOS).save(f"{out_dir}/logo_{variant}_256.png")
for v in ("twotone", "sweep"): render(v)
