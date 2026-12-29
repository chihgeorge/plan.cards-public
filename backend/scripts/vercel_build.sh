#!/bin/sh
# Vercel build for plan-cards-api (backend/vercel.json buildCommand).
# Recompressing the card PNGs keeps the bundle under Vercel's 250 MB standard size;
# past it, every cold start installs the Python packages again. Never fails the build.
set -e
cp -r ../card_templates ./card_templates
if python3 -m pip install -q --target /tmp/oxipng pyoxipng==9.1.1; then
  PYTHONPATH=/tmp/oxipng python3 scripts/shrink_card_images.py card_templates
else
  echo "WARNING: pyoxipng install failed; card images not recompressed, the bundle may exceed 250 MB"
fi
