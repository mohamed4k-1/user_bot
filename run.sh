#!/system/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"

if [ -d "/data/data/com.termux/files/usr/bin" ]; then
  case ":${PATH:-}:" in
    *":/data/data/com.termux/files/usr/bin:"*) ;;
    *) export PATH="/data/data/com.termux/files/usr/bin:${PATH:-}" ;;
  esac
fi

VENV_PY="./.venv/bin/python"

if [ ! -e "$VENV_PY" ]; then
  echo "Virtual environment missing. Creating .venv and installing dependencies..."
  PYTHON_BIN="$(command -v python3 2>/dev/null || true)"
  if [ -z "$PYTHON_BIN" ] && [ -e "/data/data/com.termux/files/usr/bin/python3" ]; then
    PYTHON_BIN="/data/data/com.termux/files/usr/bin/python3"
  fi
  if [ -z "$PYTHON_BIN" ]; then
    echo "Error: python3 not found. In Termux, run: pkg install python" >&2
    exit 1
  fi
  "$PYTHON_BIN" -m venv .venv
  ./.venv/bin/pip install --no-cache-dir -r requirements.txt
fi

if [ "${1:-}" = "--setup" ] || [ ! -f ".env" ]; then
  exec "$VENV_PY" setup_wizard.py
fi

exec "$VENV_PY" -m userbot
