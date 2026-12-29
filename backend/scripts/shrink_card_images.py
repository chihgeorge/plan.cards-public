"""Losslessly recompress the PNG card images in a card_templates copy, in place.

Vercel's build runs this on the copy it bundles (backend/vercel.json buildCommand), never
on the repository's own card_templates/. A bundle over 250 MB makes Vercel install every
Python package again on each cold start; the images are most of the bundle.

Pixels stay identical (oxipng is lossless). Never fails the build: a problem only prints a
warning, and the bundle is then just larger.
Usage: python shrink_card_images.py <card_templates dir>
"""

import sys
import time
from pathlib import Path


def main(root: Path) -> None:
    try:
        import oxipng
    except ImportError:
        print("WARNING: pyoxipng is not installed; card images left as they are")
        return
    start = time.monotonic()
    before = after = 0
    # forum_img_* are left out of the bundle (excludeFiles), so skip them.
    for path in sorted(p for p in root.rglob("*.png") if not p.name.startswith("forum_img_")):
        size = path.stat().st_size
        before += size
        try:
            oxipng.optimize(path, level=2, strip=oxipng.StripChunks.safe())
        except Exception as e:  # a .png that is really a JPEG, or a damaged file
            print(f"WARNING: left {path} as it is ({e})")
        after += path.stat().st_size
    print(
        f"Card images: {before / 1e6:.1f} MB -> {after / 1e6:.1f} MB "
        f"in {time.monotonic() - start:.0f}s"
    )


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]))
    except Exception as e:
        print(f"WARNING: card image recompression stopped ({e}); the bundle may exceed 250 MB")
