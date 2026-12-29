#!/usr/bin/env bash
# PayGuard Raspberry Pi 5 (64-bit Raspberry Pi OS) bootstrap script.
# Does NOT run the server as root. Sets up venv, locked deps, private data dir, and serial group note.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${PG_DATA_DIR:-/var/lib/payguard}"
PY_BIN="${PYTHON:-python3}"

echo "[PayGuard] App directory: ${APP_DIR}"
echo "[PayGuard] Data directory: ${DATA_DIR}"

if ! command -v "${PY_BIN}" >/dev/null 2>&1; then
  echo "ERROR: python3 not found. Install python3 python3-venv python3-pip first." >&2
  exit 1
fi

if [ ! -d "${APP_DIR}/.venv" ]; then
  "${PY_BIN}" -m venv "${APP_DIR}/.venv"
fi

"${APP_DIR}/.venv/bin/pip" install --upgrade pip
if [ -f "${APP_DIR}/requirements.lock.txt" ]; then
  "${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.lock.txt"
else
  "${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.txt"
fi
"${APP_DIR}/.venv/bin/pip" install --no-deps -e "${APP_DIR}"

if [ ! -d "${APP_DIR}/web/dist" ] && command -v npm >/dev/null 2>&1; then
  echo "[PayGuard] Building frontend assets..."
  (cd "${APP_DIR}/web" && npm ci && npm run build)
fi

if [ ! -f "${APP_DIR}/.env" ]; then
  cp "${APP_DIR}/deploy/payguard.env.example" "${APP_DIR}/.env"
  echo "[PayGuard] Created .env from deploy/payguard.env.example — review PG_SERIAL_PORT before starting."
fi

echo "[PayGuard] Preflight check..."
"${APP_DIR}/.venv/bin/python" -m payguard.preflight || true

echo ""
echo "[PayGuard] Next steps:"
echo "  1. Ensure service user is in 'dialout' group: sudo usermod -aG dialout <user>"
echo "  2. Identify ESP32 A stable path: ls -l /dev/serial/by-id/"
echo "  3. Set SIGNER_MODE=serial and PG_SERIAL_PORT=/dev/serial/by-id/... in /etc/payguard/payguard.env"
echo "  4. Install systemd unit: sudo cp deploy/payguard.service /etc/systemd/system/ && sudo systemctl enable --now payguard"
echo "  5. Check clock (offline Pi boot): timedatectl status"
