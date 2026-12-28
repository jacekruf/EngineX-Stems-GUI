#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
if [[ "$DATA_HOME" != /* ]]; then
    DATA_HOME="$HOME/.local/share"
fi
PYTHON="$DATA_HOME/enginex-stems-gui/venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
    echo "EngineX Stems GUI runtime was not found: $PYTHON" >&2
    echo "Run the graphical EngineX Stems installer again to prepare PySide6." >&2
    exit 1
fi
exec "$PYTHON" "$SCRIPT_DIR/enginex_stems_qt.py" "$@"
