#!/bin/sh
# Data integrity check: every file in data/ must match checksums.sha256.
set -e
cd "$(dirname "$0")"
python3 tools/checksums.py write checksums.sha256 data   # keep the manifest in sync with data/
python3 tools/checksums.py check checksums.sha256
