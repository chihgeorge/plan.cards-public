"""The Vercel build empties duplicate card images; the loader must serve the kept twin."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import settings
from app.services import template_loader as tl

REPO_TEMPLATES = Path(settings.card_templates_dir)
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "shrink_card_images.py"


@pytest.fixture
def templates(tmp_path, monkeypatch):
    # Two templates whose card.png and one variant are byte-identical.
    src = REPO_TEMPLATES / "chase" / "sapphire_preferred"
    for name in ("a", "b"):
        dst = tmp_path / "test" / name
        dst.mkdir(parents=True)
        shutil.copy(src / "card.yaml", dst / "card.yaml")
        shutil.copy(src / "card.png", dst / "card.png")
        shutil.copy(src / "card.png", dst / "variant.png")
    monkeypatch.setattr(settings, "card_templates_dir", str(tmp_path))
    yield tmp_path
    monkeypatch.undo()
    tl.load_templates()


def test_build_script_empties_copies_and_loader_serves_the_kept_file(templates):
    # Value: protects=every card image still serves its full bytes on Vercel after the build
    # empties duplicates; fails_when=the loader serves an emptied file, or the script empties a
    # file it did not list in _dedup.json
    # With pyoxipng installed the script also recompresses, so compare with the file it kept.
    out = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(templates)], capture_output=True, text=True, check=True
    ).stdout
    manifest = json.loads((templates / "_dedup.json").read_text())
    assert len(manifest) == 3, out
    for dup in manifest:
        assert (templates / dup).stat().st_size == 0
    (kept,) = set(manifest.values())
    original = (templates / kept).read_bytes()
    assert original.startswith(b"\x89PNG")

    tl.load_templates()
    for tid in ("test/a", "test/b"):
        assert tl.get_template_image_path(tid).read_bytes() == original
        for name in ("card.png", "variant.png"):
            assert tl.get_template_image_path_by_filename(tid, name).read_bytes() == original


def test_checkout_without_manifest_is_unchanged(templates):
    tl.load_templates()
    assert tl.get_template_image_path("test/b") == templates / "test" / "b" / "card.png"
