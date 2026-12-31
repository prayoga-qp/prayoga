# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""All PRAYOGA logo sizes and icons from the one 1024 px logo (logo.png, the "sweep" wordmark of make_logo.py).

    python tools/branding/make_icons.py [path/to/logo_1024.png]      # default: logo.png in the repository root

Writes (from the repository root):
  logo.png                             the logo, 1024 px (copied when a source is given)
  web/public/logo.png                  256 px (web header, login, about page)
  web/public/favicon.ico               16, 32, 48, 64 px  - the lotus mark (the logo without the wordmark, which is
  web/public/favicon-32.png            32 px                unreadable at icon sizes), centred on a white square
  web/public/apple-touch-icon.png      180 px
(No desktop app icons since 23 Nov 2026: PRAYOGA has no desktop apps.)
"""
from __future__ import annotations

import os
import shutil
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORDMARK_TOP = 715          # px in the 1024 logo: the wordmark and its flourish lie below (make_logo.py: capTop 728)


def mark(logo: Image.Image) -> Image.Image:
    """The lotus without the wordmark, on a white square with a small margin, 1024 px."""
    a = np.asarray(logo.convert("RGB")).astype(int)
    top = a[:WORDMARK_TOP]
    ys, xs = np.nonzero((255 * 3 - top.sum(axis=2)) > 30)            # not (nearly) white
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    crop = logo.convert("RGB").crop(box)
    side = int(max(crop.size) * 1.08)
    sq = Image.new("RGB", (side, side), (255, 255, 255))
    sq.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))
    return sq.resize((1024, 1024), Image.LANCZOS)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    logo_path = os.path.join(ROOT, "logo.png")
    if argv:
        shutil.copyfile(argv[0], logo_path)
    logo = Image.open(logo_path)
    if logo.size != (1024, 1024):
        raise SystemExit(f"logo.png must be 1024 x 1024 px (is {logo.size})")
    web = os.path.join(ROOT, "web", "public")
    logo.convert("RGB").resize((256, 256), Image.LANCZOS).save(os.path.join(web, "logo.png"), optimize=True)
    m = mark(logo)
    m.save(os.path.join(web, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    m.resize((32, 32), Image.LANCZOS).save(os.path.join(web, "favicon-32.png"), optimize=True)
    m.resize((180, 180), Image.LANCZOS).save(os.path.join(web, "apple-touch-icon.png"), optimize=True)
    print("written: logo.png, web/public/{logo.png, favicon.ico, favicon-32.png, apple-touch-icon.png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
