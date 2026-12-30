"""Standalone Raspberry Pi USB serial bridge for the PayGuard Physical Monitor Console.

Use this ONLY if you prefer running the monitor console as a separate process talking to the
PayGuard HTTP API (for example via systemd `payguard-monitor.service`).

Alternatively, simply set `PG_MONITOR_PORT=/dev/ttyUSB0` on the main PayGuard server to run
the exact same `MonitorSerialBridge` in-process!

Usage:
  python scripts/monitor_serial_service.py --port /dev/ttyUSB0 --api-url http://127.0.0.1:8000
Requires PG_OWNER_TOKEN in the environment (never hardcoded).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys
import time
import urllib.error
import urllib.request

_BTN_RE = re.compile(r"^BTN\|(\d{1,10})\|(STOP|RESUME|NEXT|PREV)\|([A-Za-z0-9_-]{1,32})$")
_HELLO_RE = re.compile(r"^HELLO\|([A-Za-z0-9._-]{1,24})\|([A-Za-z0-9_-]{1,32})$")
_PONG_RE = re.compile(r"^PONG\|([A-Za-z0-9_-]{1,32})$")
MAX_LINE_BYTES = 200
COOLDOWN_S = 0.35

_running = True


def _stop_signal(_sig: int, _frame: object) -> None:
    global _running
    _running = False


def _clean(val: str | None, limit: int) -> str:
    safe = "".join(ch if 32 <= ord(ch) <= 126 and ch not in "|;\r\n" else " " for ch in str(val or "-"))
    safe = " ".join(safe.split())
    return (safe or "-")[:limit]


def _api_call(base_url: str, token: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _state_frame(st: dict) -> str:
    sel = st.get("selected_alert")
    if sel:
        agent = _clean(sel.get("agent_id"), 16)
        seller = _clean(sel.get("seller_id"), 14)
        amt = _clean(str(sel.get("amount_inr", "INR 0.00")).replace("₹", "INR "), 14)
        cat = _clean(sel.get("category"), 10)
        reason = _clean(sel.get("reason_code"), 18)
    else:
        agent, seller, amt, cat, reason = "idle", "-", "INR 0.00", "NONE", "NO_ALERTS"
    base = (
        f"STATE|{st.get('system_state','MONITORING')}|{st.get('active_requests',0)}|"
        f"{st.get('suspicious_count',0)}|{st.get('alert_index',0)}|{st.get('alert_total',0)}|"
        f"{agent}|{seller}|{amt}|{cat}|{reason}"
    )
    if st.get("oled_mode") and not st.get("stopped"):
        om = _clean(st.get("oled_mode"), 20)
        ol1 = _clean(st.get("oled_line1"), 24)
        ol2 = _clean(st.get("oled_line2"), 24)
        return f"{base}|{om}|{ol1}|{ol2}\n"
    return base + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="PayGuard ESP32 Monitor Console Serial Service")
    parser.add_argument("--port", default=os.environ.get("PG_MONITOR_PORT", "/dev/ttyUSB0"))
    parser.add_argument("--baud", type=int, default=int(os.environ.get("PG_MONITOR_BAUD", "115200")))
    parser.add_argument("--api-url", default=os.environ.get("PG_API_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args()

    token = os.environ.get("PG_OWNER_TOKEN", "").strip()
    if not token:
        print("ERROR: Set PG_OWNER_TOKEN in the environment before running monitor_serial_service.py.", file=sys.stderr)
        return 2

    try:
        import serial  # type: ignore[import-untyped]
    except ImportError:
        print("ERROR: pyserial is not installed. Run `pip install pyserial`.", file=sys.stderr)
        return 2

    signal.signal(signal.SIGINT, _stop_signal)
    signal.signal(signal.SIGTERM, _stop_signal)

    last_seq: dict[str, int] = {}
    last_btn_t: dict[str, float] = {}
    backoff = 1.0

    print(f"[monitor] Starting bridge on {args.port} @ {args.baud} -> {args.api_url}")
    while _running:
        ser = None
        try:
            ser = serial.Serial(args.port, args.baud, timeout=0.25)
            backoff = 1.0
            print(f"[monitor] Connected to ESP32 monitor console on {args.port}")
            buf = bytearray()
            last_push = 0.0
            last_ping = 0.0

            while _running:
                chunk = ser.read(256)
                if chunk:
                    for b in chunk:
                        if b == 10:
                            raw = bytes(buf)
                            buf.clear()
                            if len(raw) > MAX_LINE_BYTES:
                                ser.write(b"ACK|0|ERR|LINE_TOO_LONG\n")
                                continue
                            try:
                                line = raw.decode("ascii").strip()
                            except UnicodeDecodeError:
                                ser.write(b"ACK|0|ERR|NON_ASCII\n")
                                continue
                            if not line:
                                continue
                            if _HELLO_RE.match(line):
                                ser.write(b"ACK|0|HELLO|OK\n")
                                last_push = 0.0
                            elif _PONG_RE.match(line):
                                pass
                            elif m := _BTN_RE.match(line):
                                seq, btn, boot = int(m.group(1)), m.group(2), m.group(3)
                                now_m = time.monotonic()
                                if seq <= last_seq.get(boot, -1) or (now_m - last_btn_t.get(btn, -1e9)) < COOLDOWN_S:
                                    ser.write(f"ACK|{seq}|{btn}|DEDUP\n".encode("ascii"))
                                    continue
                                last_seq[boot] = seq
                                last_btn_t[btn] = now_m
                                try:
                                    if btn == "STOP":
                                        res = _api_call(args.api_url, token, "POST", "/api/stop", {"reason": "Physical Emergency STOP (monitor console)."})
                                        ser.write(f"ACK|{seq}|STOP|STOPPED\n".encode("ascii"))
                                        print(f"[monitor] Emergency STOP enforced (gen {res.get('auth_generation')})")
                                    elif btn == "RESUME":
                                        # Match in-process bridge: physical Button 2 CANNOT clear or initiate Stop clearance.
                                        cur = _api_call(args.api_url, token, "GET", "/api/monitor/status")
                                        if cur.get("stopped"):
                                            ser.write(f"ACK|{seq}|RESUME|RECOVERY_REQUIRED\n".encode("ascii"))
                                        else:
                                            res = _api_call(args.api_url, token, "POST", "/api/monitor/button", {"button": "RESUME"})
                                            ser.write(f"ACK|{seq}|RESUME|{res.get('result','RESUMED')}\n".encode("ascii"))
                                    else:
                                        res = _api_call(args.api_url, token, "POST", "/api/monitor/button", {"button": btn})
                                        ser.write(f"ACK|{seq}|{btn}|{res.get('result','OK')}\n".encode("ascii"))
                                    last_push = 0.0
                                except urllib.error.HTTPError as he:
                                    print(f"[monitor] API HTTP {he.code} for {btn}", file=sys.stderr)
                                    ser.write(f"ACK|{seq}|{btn}|HTTP_{he.code}\n".encode("ascii"))
                                except Exception as ex:
                                    print(f"[monitor] API error for {btn}: {ex}", file=sys.stderr)
                                    ser.write(f"ACK|{seq}|{btn}|API_ERR\n".encode("ascii"))
                            else:
                                ser.write(b"ACK|0|ERR|INVALID_FRAME\n")
                        elif len(buf) <= MAX_LINE_BYTES:
                            buf.append(b)
                        else:
                            buf.clear()
                            ser.write(b"ACK|0|ERR|LINE_TOO_LONG\n")

                now_m = time.monotonic()
                if now_m - last_push >= 1.5:
                    try:
                        st = _api_call(args.api_url, token, "GET", "/api/monitor/status")
                        ser.write(_state_frame(st).encode("ascii"))
                    except Exception:
                        pass
                    last_push = now_m
                if now_m - last_ping >= 3.0:
                    ser.write(f"PING|{int(time.time())}\n".encode("ascii"))
                    last_ping = now_m
        except Exception as exc:
            print(f"[monitor] USB link unavailable ({exc}). Retrying in {backoff:.1f}s (backend Stop remains enforced).", file=sys.stderr)
            time.sleep(backoff)
            backoff = min(backoff * 1.5, 5.0)
        finally:
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
