#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export STUDIO_ROOT="${STUDIO_ROOT:-$HOME/audiobook-project}"
export STUDIO_PORT="${STUDIO_PORT:-8765}"
export STUDIO_PYTHON="${STUDIO_PYTHON:-$STUDIO_ROOT/.venv/bin/python}"
if [[ ! -x "$STUDIO_PYTHON" ]]; then
  printf 'Cannot find the existing Python at %s\nSet STUDIO_ROOT or STUDIO_PYTHON as shown in CONTRIBUTING.md.\n' "$STUDIO_PYTHON" >&2
  exit 1
fi
exec "$STUDIO_PYTHON" -m audiobook_studio "$@"
