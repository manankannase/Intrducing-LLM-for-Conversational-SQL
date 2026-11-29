#!/usr/bin/env bash
# Push the committed HEAD to a Hugging Face Docker Space.
# Usage: scripts/deploy_hf.sh <hf-username>/<space-name>
# Needs a Hugging Face login with write access (`hf auth login --add-to-git-credential`).
set -euo pipefail
SPACE="${1:?usage: scripts/deploy_hf.sh <hf-username>/<space-name>}"
REPO_ROOT="$(git rev-parse --show-toplevel)"
REV="$(git -C "$REPO_ROOT" rev-parse --short HEAD)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

git -C "$REPO_ROOT" archive HEAD | tar -x -C "$TMP"
rm -f "$TMP/video.mp4"                                        # demo video is not needed in the Space
cat "$REPO_ROOT/deploy/hf-space-header.md" "$REPO_ROOT/README.md" > "$TMP/README.md"  # Space config

cd "$TMP"
git init -q -b main
git add -A
git -c user.name="deploy" -c user.email="deploy@localhost" commit -qm "Deploy $REV"
git push --force "https://huggingface.co/spaces/$SPACE" main
echo "Pushed $REV to https://huggingface.co/spaces/$SPACE"
