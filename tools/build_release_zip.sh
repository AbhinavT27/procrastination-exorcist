#!/usr/bin/env bash
# Build download/procrastination-exorcist.zip for the Claude app upload.
# The folder inside must be named exactly "procrastination-exorcist" (= the skill name).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist download/procrastination-exorcist.zip && mkdir -p dist/stage/procrastination-exorcist download
cp -r SKILL.md LICENSE README.md scripts samples references dist/stage/procrastination-exorcist/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} +
(cd dist/stage && zip -qr ../../download/procrastination-exorcist.zip procrastination-exorcist)
rm -rf dist
echo "built download/procrastination-exorcist.zip"
