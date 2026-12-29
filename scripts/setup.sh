#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== Agy to Web Installer ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.10+) is required." >&2
  exit 1
fi

echo "==> Setting up Python virtual environment..."
python3 -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -e . -q

if command -v npm >/dev/null 2>&1; then
  echo "==> Installing frontend dependencies & building static bundle..."
  (cd frontend && npm install --no-audit --no-fund && npm run build)
else
  echo "Warning: npm not found. Install Node.js 18+ and run: cd frontend && npm install && npm run build"
fi

if [[ "${1:-}" == "--cli" ]]; then
  echo "==> Launching CLI setup wizard..."
  .venv/bin/python -m agy_web setup
else
  echo ""
  echo "Installation complete!"
  echo "1. Make sure 'agy server start' is running."
  echo "2. Start the web server: ./scripts/run.sh"
  echo "3. Open http://127.0.0.1:8797 (or http://<server-ip>:8797) to finish setup with the Web Onboarding Wizard."
  echo "   (Or run './scripts/setup.sh --cli' to configure via terminal.)"
fi
