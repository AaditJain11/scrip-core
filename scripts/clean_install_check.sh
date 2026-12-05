#!/usr/bin/env bash
set -euo pipefail

TAG="${1:-v0.1.0}"
REPO_URL="${2:-https://github.com/AaditJain11/scrip-core}"

if [[ ! "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "ERROR: Invalid tag format: $TAG (expected vX.Y.Z)" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

python3 -m venv "$TMP_DIR/venv"
"$TMP_DIR/venv/bin/python" -m pip install --upgrade pip
"$TMP_DIR/venv/bin/python" -m pip install "scrip @ git+${REPO_URL}@${TAG}"
"$TMP_DIR/venv/bin/python" -c "import scrip; print(scrip.__version__)"
