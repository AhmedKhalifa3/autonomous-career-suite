#!/usr/bin/env bash
# ==============================================================================
# Autonomous Career Suite installer for macOS and Linux.
#
#   ./install.sh                 # set up everything
#   ./install.sh --help          # see options (passed through to install.py)
#
# Finds a Python 3.10+ on this machine and runs install.py with it.
# Set PYTHON=/path/to/python to choose the interpreter yourself.
# ==============================================================================
set -euo pipefail

cd "$(dirname "$0")"

is_supported() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}

find_python() {
    if [ -n "${PYTHON:-}" ]; then
        echo "$PYTHON"
        return
    fi
    local candidates=(python3.12 python3.13 python3.11 python3.10 python3.14 python3 python)
    local dirs=("" /opt/homebrew/bin/ /usr/local/bin/ /Library/Frameworks/Python.framework/Versions/Current/bin/)
    for dir in "${dirs[@]}"; do
        for name in "${candidates[@]}"; do
            local exe="${dir}${name}"
            if { [ -z "$dir" ] && command -v "$exe" >/dev/null 2>&1; } || [ -x "$exe" ]; then
                if is_supported "$exe"; then
                    echo "$exe"
                    return
                fi
            fi
        done
    done
    # uv-managed Pythons (https://docs.astral.sh/uv/)
    if command -v uv >/dev/null 2>&1; then
        local uv_py
        uv_py="$(uv python find '>=3.10' 2>/dev/null || true)"
        if [ -n "$uv_py" ] && is_supported "$uv_py"; then
            echo "$uv_py"
            return
        fi
    fi
    true
}

PY="$(find_python)"
if [ -z "$PY" ]; then
    echo "ERROR: The Autonomous Career Suite needs Python 3.10 or newer, and none was found." >&2
    echo >&2
    if [ "$(uname -s)" = "Darwin" ]; then
        echo "Install one, then run ./install.sh again:" >&2
        echo "    brew install python@3.12 python-tk@3.12" >&2
        echo "or download the macOS installer from https://www.python.org/downloads/" >&2
        echo "(The Python 3.9 that ships with macOS is too old for the MCP library.)" >&2
    else
        echo "Install one, then run ./install.sh again. On Ubuntu / Debian:" >&2
        echo "    sudo apt install python3.12 python3.12-venv python3-tk" >&2
        echo "or use your distribution's package manager, pyenv, or uv." >&2
    fi
    exit 1
fi

if ! is_supported "$PY"; then
    echo "ERROR: $PY is older than Python 3.10." >&2
    exit 1
fi

exec "$PY" install.py "$@"
