#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
ARCH="${1:-amd64}"

if [[ "$ARCH" != "x86" && "$ARCH" != "amd64" ]]; then
    echo "Usage: $0 [x86|amd64]" >&2
    exit 2
fi

# Install missing prerequisites interactively with dnf. dnf will ask for
# confirmation before installing unless the caller has configured otherwise.
PACKAGES=()
command -v python3 >/dev/null 2>&1 || PACKAGES+=(python3)
command -v clang-cl >/dev/null 2>&1 || PACKAGES+=(clang)

if ((${#PACKAGES[@]})); then
    if ! command -v sudo >/dev/null 2>&1; then
        echo "Missing prerequisites: ${PACKAGES[*]}. Install them with sudo dnf." >&2
        exit 1
    fi
    sudo dnf install "${PACKAGES[@]}"
fi

command -v python3 >/dev/null 2>&1 || {
    echo "python3 is still unavailable after package installation." >&2
    exit 1
}
command -v clang-cl >/dev/null 2>&1 || {
    echo "clang-cl is still unavailable. Ensure the LLVM clang package is installed and in PATH." >&2
    exit 1
}

exec python3 "$SCRIPT_DIR/generate-clangd-db.py" \
    --root "$ROOT" \
    --arch "$ARCH" \
    --platform linux
