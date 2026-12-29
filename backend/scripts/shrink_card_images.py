"""Shrink the card images in a card_templates copy, in place, without changing a pixel.

Vercel's build runs this on the copy it bundles (backend/scripts/vercel_build.sh), never
on the repository's own card_templates/. Past 225 MiB (the Python builder's
LAMBDA_SIZE_THRESHOLD_BYTES), Vercel installs every package again on each cold start;
the images are most of the bundle.

1. Recompress each PNG losslessly with oxipng.
2. Empty each image that is byte-for-byte a copy of another one with the same extension, and
   record it in _dedup.json; app.services.template_loader serves the kept file in its place.

Never fails the build: a problem prints a warning, and the bundle is just larger.
Usage: python shrink_card_images.py <card_templates dir>
"""

import hashlib
import json
import sys
import time
from pathlib import Path

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")  # as in template_loader


def recompress(root: Path) -> None:
    try:
        import oxipng
    except ImportError:
        print("WARNING: pyoxipng is not installed; PNGs left as they are")
        return
    start = time.monotonic()
    before = after = 0
    # forum_img_* are left out of the bundle (excludeFiles), so skip them.
    for path in sorted(p for p in root.rglob("*.png") if not p.name.startswith("forum_img_")):
        before += path.stat().st_size
        try:
            oxipng.optimize(path, level=2, strip=oxipng.StripChunks.safe())
        except Exception as e:  # a .png that is really a JPEG, or a damaged file
            print(f"WARNING: left {path.relative_to(root)} as it is ({e})")
        after += path.stat().st_size
    print(f"PNGs: {before / 2**20:.1f} MiB -> {after / 2**20:.1f} MiB in {time.monotonic() - start:.0f}s")


def dedupe(root: Path) -> None:
    kept: dict[tuple[str, str], Path] = {}
    manifest: dict[str, str] = {}
    saved = 0
    # Only images inside a card folder (issuer/card/...): top-level files such as
    # placeholder.png are opened by name.
    for path in sorted(p for p in root.glob("*/*/**/*") if p.is_file()):
        if path.suffix.lower() not in IMAGE_EXTENSIONS or path.name.startswith("forum_img_"):
            continue
        key = (path.suffix.lower(), hashlib.sha256(path.read_bytes()).hexdigest())
        if key not in kept:
            kept[key] = path
            continue
        saved += path.stat().st_size
        manifest[path.relative_to(root).as_posix()] = kept[key].relative_to(root).as_posix()
    # Manifest first: if emptying stops halfway, a listed file that is still whole only
    # points at its identical twin, while an emptied file that is not listed would serve 0 bytes.
    (root / "_dedup.json").write_text(json.dumps(manifest, indent=0, sort_keys=True))
    for dup in manifest:
        (root / dup).write_bytes(b"")  # kept, so directory scans still list it
    print(f"Duplicate images: {len(manifest)} emptied, {saved / 2**20:.1f} MiB saved")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for step in (recompress, dedupe):
        try:
            step(root)
        except Exception as e:
            print(f"WARNING: {step.__name__} stopped ({e}); the bundle may exceed 225 MiB")
