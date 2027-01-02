#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

echo "=== Agy to Web Installer ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.10+) is required." >&2
  exit 1
fi

# 1. Check & optionally install Antigravity CLI (`agy`)
if ! command -v agy >/dev/null 2>&1; then
  echo "==> Antigravity CLI ('agy') was not found on this machine."
  INSTALL_AGY="y"
  if [[ -t 0 && "${1:-}" != "--yes" ]]; then
    read -r -p "Install Antigravity CLI now via official installer? [Y/n] " REPLY || true
    if [[ "${REPLY:-Y}" =~ ^[Nn]$ ]]; then
      INSTALL_AGY="n"
    fi
  fi
  if [[ "$INSTALL_AGY" == "y" ]]; then
    echo "==> Installing Antigravity CLI..."
    curl -fsSL https://antigravity.google/cli/install.sh | bash
    export PATH="$HOME/.local/bin:$PATH"
  else
    echo "Skipped agy install. You can install it later from the Web Onboarding Wizard or:"
    echo "  curl -fsSL https://antigravity.google/cli/install.sh | bash"
  fi
else
  echo "==> Found agy CLI: $(command -v agy)"
fi

# 2. Check agy auth & shared server (best effort)
if command -v agy >/dev/null 2>&1; then
  if agy login --status >/dev/null 2>&1; then
    echo "==> agy account: signed in"
    if ! agy server status >/dev/null 2>&1; then
      echo "==> Starting shared agy server..."
      agy server start || true
    fi
  else
    echo "==> Note: agy is not signed in yet. Run 'agy login --no-browser' (or 'agy login') to sign in."
  fi
fi

# 3. Python virtual environment & backend
echo "==> Setting up Python virtual environment..."
python3 -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -e . -q

# 4. Frontend static bundle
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
  echo "1. Start the web server: ./scripts/run.sh"
  echo "2. Open http://127.0.0.1:8797 (or http://<server-ip>:8797) to finish setup with the Web Onboarding Wizard."
  echo "   (Or run './scripts/setup.sh --cli' to configure via terminal.)"
fi
