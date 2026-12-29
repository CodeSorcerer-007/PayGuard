"""End-to-end Playwright verification against the real running PayGuard server serving web/dist.

Walks the redesigned 4-step progressively unfolding flow offline (blocking all non-loopback
requests), checks zero horizontal overflow at 1366x768, 1440x900, and 390x844, runs Safety Lab
checks + Emergency Stop reload persistence, and captures crisp screenshots of every step.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
SHOT_DIR = REPO / "docs" / "screenshots"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(port: int, timeout_s: float = 15.0) -> None:
    import urllib.request

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"Server did not become ready on port {port}")


def _check_no_overflow(page, label: str) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"Horizontal overflow at {label}"


def main() -> int:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    for old_png in SHOT_DIR.glob("*.png"):
        old_png.unlink()

    port = _free_port()
    console_errors: list[str] = []
    blocked_external: list[str] = []

    with tempfile.TemporaryDirectory() as td:
        env = os.environ.copy()
        env.update(
            {
                "SIGNER_MODE": "simulator",
                "PG_HOST": "127.0.0.1",
                "PG_PORT": str(port),
                "PG_DATA_DIR": str(Path(td) / "e2e_ws"),
                "PG_DEMO_MODE": "true",
                "PG_LOCAL_DEMO_BOOTSTRAP": "true",
                "PG_WEB_DIST_DIR": str(REPO / "web" / "dist"),
            }
        )
        log_path = Path(td) / "server.log"
        log_fh = open(log_path, "w", encoding="utf-8")
        proc = subprocess.Popen(
            [str(REPO / ".venv" / "Scripts" / "python.exe"), "-m", "payguard"],
            cwd=str(REPO),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )
        try:
            _wait_ready(port)
            base_url = f"http://127.0.0.1:{port}"
            with sync_playwright() as p:
                browser = p.chromium.launch()
                ctx = browser.new_context(viewport={"width": 1366, "height": 768})
                page = ctx.new_page()

                def route_guard(route):
                    url = route.request.url
                    if url.startswith("http://127.0.0.1") or url.startswith("ws://127.0.0.1") or url.startswith("data:"):
                        route.continue_()
                    else:
                        blocked_external.append(url)
                        route.abort()

                page.route("**/*", route_guard)
                page.on("pageerror", lambda err: console_errors.append(str(err)))
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

                # Step 1: Ask
                page.goto(base_url, wait_until="networkidle")
                page.get_by_role("heading", name="Tell your assistant what to buy.").wait_for()
                page.get_by_role("button", name="Stop", exact=True).wait_for()
                _check_no_overflow(page, "1366x768 step1")
                time.sleep(1.1)
                page.screenshot(path=str(SHOT_DIR / "01_step1_ask_1366x768.png"), full_page=True)

                # Continue -> Step 2: Approve (boarding-pass + Pocket Key)
                page.get_by_role("button", name="Continue").click()
                page.get_by_role("heading", name="Review and approve on your Key.").wait_for()
                page.get_by_role("button", name="Next (1/3)").wait_for()
                _check_no_overflow(page, "1366x768 step2")
                time.sleep(1.2)
                page.screenshot(path=str(SHOT_DIR / "02_step2_approve_1366x768.png"), full_page=True)

                # Page through all 3 screens, then approve -> Signing Stamp -> auto-unfolds Step 3
                page.get_by_role("button", name="Next (1/3)").click()
                page.get_by_role("button", name="Next (2/3)").click()
                page.get_by_role("button", name="Approve on Key").click()
                page.get_by_role("heading", name="Two tickets look identical. Test what happens.").wait_for()
                _check_no_overflow(page, "1366x768 step3")
                time.sleep(1.0)
                page.screenshot(path=str(SHOT_DIR / "03_step3_tickets_1366x768.png"), full_page=True)

                # Try unapproved seller first -> Step 4: Blocked (₹0 spent)
                page.get_by_role("button", name="Try this unapproved seller").click()
                page.get_by_text("₹0 spent").wait_for()
                page.get_by_role("heading", name="Blocked: unapproved seller").wait_for()
                _check_no_overflow(page, "1366x768 step4 blocked")
                time.sleep(1.1)
                page.screenshot(path=str(SHOT_DIR / "04_step4_blocked_1366x768.png"), full_page=True)

                # Now try approved seller -> Step 4: Paid (₹750 paid) + verify inline receipt tamper check
                page.get_by_role("button", name="Now try the approved seller").click()
                page.get_by_text("₹750 paid").wait_for()
                page.get_by_text("₹9,250").first.wait_for()
                page.get_by_role("button", name="Verify this receipt").click()
                page.get_by_text("Original receipt: Genuine & unchanged").wait_for()
                _check_no_overflow(page, "1366x768 step4 paid")
                time.sleep(1.0)
                page.screenshot(path=str(SHOT_DIR / "05_step4_paid_1366x768.png"), full_page=True)

                # Activity tab
                page.get_by_role("button", name="Activity", exact=True).click()
                page.get_by_role("heading", name="Activity", exact=True).wait_for()
                page.get_by_text("Balance matches ledger").wait_for()
                _check_no_overflow(page, "1366x768 activity")
                time.sleep(0.95)
                page.screenshot(path=str(SHOT_DIR / "06_activity_1366x768.png"), full_page=True)

                # Safety Lab at 1440x900: run 20 simultaneous requests test
                page.set_viewport_size({"width": 1440, "height": 900})
                page.get_by_role("button", name="Safety Lab", exact=True).click()
                page.get_by_role("heading", name="Safety Lab", exact=True).wait_for()
                race_card = page.locator("div.lab-row", has_text="20 concurrent requests")
                race_card.get_by_role("button", name="Run test").click()
                page.get_by_text("1 paid, 19 blocked. Balance unchanged.").wait_for(timeout=20000)
                _check_no_overflow(page, "1440x900 safety lab")
                time.sleep(0.8)
                page.screenshot(path=str(SHOT_DIR / "07_safety_lab_1440x900.png"), full_page=True)

                # Verify Receipt tab in Safety Lab
                page.get_by_role("tab", name="Verify Receipt").click()
                page.get_by_role("button", name="Test changing ₹1").click()
                page.get_by_text("Tampering detected").wait_for()

                # Hardware Monitoring Console (additive): multi-agent burst + STOP sync + reload persistence
                page.set_viewport_size({"width": 1366, "height": 768})
                mon_sec = page.get_by_label("Hardware Monitoring Console")
                mon_sec.scroll_into_view_if_needed()
                mon_sec.get_by_role("button", name="Run Multi-Agent Demo").click()
                mon_sec.get_by_text("Multi-agent burst complete:").wait_for(timeout=20000)
                assert mon_sec.get_by_test_id("monitor-state-badge").inner_text().strip() == "ALERT"
                assert int(mon_sec.get_by_test_id("monitor-suspicious-count").inner_text().strip()) >= 1
                _check_no_overflow(page, "1366x768 monitor console")
                time.sleep(0.5)
                mon_sec.screenshot(path=str(SHOT_DIR / "09_monitor_console_1366x768.png"))

                # Trigger STOP via Hardware Monitoring Console -> dashboard must immediately reflect STOPPED
                mon_sec.get_by_role("button", name="Simulate STOP").click()
                page.get_by_text("All spending is paused.").wait_for()
                assert mon_sec.get_by_test_id("monitor-state-badge").inner_text().strip() == "STOPPED"
                page.reload(wait_until="domcontentloaded")
                page.get_by_text("All spending is paused.").wait_for(timeout=15000)
                assert page.get_by_test_id("monitor-state-badge").inner_text().strip() == "STOPPED"
                page.set_viewport_size({"width": 390, "height": 844})
                _check_no_overflow(page, "390x844 mobile")
                time.sleep(0.65)
                page.screenshot(path=str(SHOT_DIR / "08_mobile_390x844.png"), full_page=True)

                browser.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            log_fh.close()

    summary = {
        "status": "PASS" if not console_errors and not blocked_external else "CHECK",
        "console_errors": console_errors,
        "blocked_external_requests": blocked_external,
        "screenshots": sorted(str(p.relative_to(REPO)) for p in SHOT_DIR.glob("*.png")),
    }
    print(json.dumps(summary, indent=2))
    return 0 if (not console_errors and not blocked_external) else 1


if __name__ == "__main__":
    raise SystemExit(main())
