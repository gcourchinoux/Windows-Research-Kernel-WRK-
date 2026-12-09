#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
ARCH="${1:-amd64}"

if [[ "$ARCH" != "x86" && "$ARCH" != "amd64" ]]; then
    echo "Usage: $0 [x86|amd64]" >&2
    exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 is required. Install it with: sudo dnf install python3" >&2
    exit 1
fi

if ! command -v clang >/dev/null 2>&1; then
    echo "clang is required. Install it with: sudo dnf install clang" >&2
    exit 1
fi

exec python3 "$SCRIPT_DIR/generate-clangd-db.py" \
    --root "$ROOT" \
    --arch "$ARCH" \
    --platform linux
