#!/bin/sh
# Offline only: no screen capture, game input or live-log writes.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
command -v tesseract >/dev/null || { printf 'Missing OCR engine: install with brew install tesseract\n' >&2; exit 1; }
swift build --product ButcherHeroApp
swift build --product ButcherHeroAutomation
swift test --filter '(Reward(Corpus|InputGeometry|Capture)?|Crystal(Result)?|EventEnd)Tests'
python3 -m unittest discover -s tests -p 'test_git_test_gate.py'
python3 -m unittest discover -s tests -p 'test_makefile.py' -v
python3 -m unittest discover -s tests -p 'test_save_hash.py'
python3 -m unittest discover -s tests -p 'test_save_edit.py'
printf '\nAll reward recognition and statistics checks passed.\n'
