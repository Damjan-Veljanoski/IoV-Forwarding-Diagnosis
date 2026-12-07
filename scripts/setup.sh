#!/usr/bin/env bash
# Create .venv and install the pinned dependencies (macOS / Linux).
# Usage: bash scripts/setup.sh            (auto-detects python3.12, python3.11, python3)
#        PYTHON=python3.11 bash scripts/setup.sh
set -euo pipefail

cd "$(dirname "$0")/.."

if [ -z "${PYTHON:-}" ]; then
    for candidate in python3.12 python3.11 python3; do
        if command -v "$candidate" >/dev/null 2>&1; then PYTHON="$candidate"; break; fi
    done
fi
if [ -z "${PYTHON:-}" ]; then
    echo "No Python found. Install Python 3.11 or 3.12 and retry." >&2
    exit 1
fi

"$PYTHON" -c "import sys; assert sys.version_info >= (3, 11), 'Use Python 3.11 or newer'" || {
    echo "$PYTHON is $("$PYTHON" --version 2>&1). Set PYTHON to a 3.11/3.12 interpreter, e.g. PYTHON=python3.12 bash scripts/setup.sh" >&2
    exit 1
}
echo "Using $("$PYTHON" --version 2>&1) at $(command -v "$PYTHON")"

if [ ! -x .venv/bin/python ]; then
    "$PYTHON" -m venv .venv
fi

.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
.venv/bin/python -m pip check
mkdir -p artifacts/local
.venv/bin/python scripts/check_environment.py --output artifacts/local/environment.json

echo
echo "Setup complete. Activate with:  source .venv/bin/activate"
