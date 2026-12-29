#!/usr/bin/env bash
# Single-command PayGuard starter for Raspberry Pi OS (single worker owns the serial ports).
# Supports dual-mode operation via env vars:
#   Software-Only     : SIGNER_MODE=simulator (leave PG_SERIAL_PORT and PG_MONITOR_PORT empty)
#   Hybrid (1 ESP32)  : SIGNER_MODE=serial + PG_SERIAL_PORT=/dev/serial/by-id/... OR simulator + PG_MONITOR_PORT=...
#   Hardware-Combined : SIGNER_MODE=serial + PG_SERIAL_PORT=... + PG_MONITOR_PORT=...
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "${APP_DIR}"

if [ -f "${APP_DIR}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${APP_DIR}/.env"
  set +a
fi

SIGNER_MODE="${SIGNER_MODE:-simulator}"
PG_SERIAL_PORT="${PG_SERIAL_PORT:-}"
PG_MONITOR_PORT="${PG_MONITOR_PORT:-}"

if [ "${SIGNER_MODE}" = "serial" ] && [ -n "${PG_SERIAL_PORT}" ] && [ -n "${PG_MONITOR_PORT}" ] && [ "${PG_SERIAL_PORT}" = "${PG_MONITOR_PORT}" ]; then
  echo "ERROR: Port conflict: PG_SERIAL_PORT and PG_MONITOR_PORT cannot be identical (${PG_SERIAL_PORT})." >&2
  exit 1
fi

if [ "${SIGNER_MODE}" = "serial" ] && [ -n "${PG_MONITOR_PORT}" ]; then
  PROFILE="HARDWARE-COMBINED"
elif [ "${SIGNER_MODE}" = "serial" ] || [ -n "${PG_MONITOR_PORT}" ]; then
  PROFILE="HYBRID"
else
  PROFILE="SOFTWARE-ONLY"
fi

echo "Starting PayGuard [${PROFILE}] (SIGNER_MODE=${SIGNER_MODE}, PG_SERIAL_PORT=${PG_SERIAL_PORT:-none}, PG_MONITOR_PORT=${PG_MONITOR_PORT:-none})"
exec "${APP_DIR}/.venv/bin/python" -m payguard
