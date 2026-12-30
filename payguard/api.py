"""FastAPI application factory, strict Pydantic v2 schemas, auth/CSRF, WebSocket, and SPA serving."""

from __future__ import annotations

import asyncio
import json
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from payguard import __version__
from payguard.agent import LiveOllamaAdapter, evaluate_offers_for_limit, run_scripted_planner
from payguard.auth import (
    Principal,
    WorkspaceCredentials,
    authenticate_websocket,
    load_or_create_credentials,
    make_csrf_token,
    require_roles,
    resolve_principal,
    validate_origin,
)
from payguard.canonical import parse_inr_to_paise, strict_json_loads, validate_paise
from payguard.config import Settings, load_settings
from payguard.crypto import random_id_hex
from payguard.events import EventHub
from payguard.hardware import classify_runtime_profile, list_serial_ports, validate_port_assignment
from payguard.monitor_console import MonitorConsoleController, MonitorSerialBridge, run_multi_agent_demo
from payguard.reasons import ReasonCode
from payguard.scenarios import SCENARIO_CATALOG, run_attack_scenario
from payguard.security_lab import (
    build_security_report,
    run_all_security_tests,
    run_multi_agent_attack,
    run_security_test,
    security_lab_status,
    start_security_demo,
    verify_demo_stop_and_resume,
)
from payguard.service import PayGuardService, ServiceError
from payguard.signer import SimulatorSignerTransport
from payguard.verify import verify_evidence


# --- Strict Pydantic Schemas ---


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=8, max_length=256)


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=3, max_length=400)
    origin: str | None = Field(default=None, max_length=8)
    destination: str | None = Field(default=None, max_length=8)
    travel_date: str | None = Field(default=None, max_length=8)
    purpose: str | None = Field(default=None, max_length=16)
    passengers: int | None = Field(default=None, ge=1, le=20)
    limit_paise: int | None = Field(default=None, ge=1)
    inclusive_limit: bool | None = None
    mode: Literal["LIMIT", "EXACT"] | None = None
    seller_id: str | None = Field(default=None, max_length=64)
    uses: int | None = Field(default=None, ge=1, le=20)

    @field_validator("limit_paise")
    @classmethod
    def check_limit_int(cls, v: int | None) -> int | None:
        if v is not None:
            validate_paise(v)
        return v


class PermissionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str | None = Field(default=None, max_length=64)
    seller_id: str = Field(default="redbus_demo", max_length=64)
    purpose: str = Field(default="BUS", max_length=16)
    origin: str = Field(default="CHE", max_length=8)
    destination: str = Field(default="BLR", max_length=8)
    travel_date: str | None = Field(default=None, max_length=8)
    passengers: int = Field(default=1, ge=1, le=20)
    amount_paise: int | None = Field(default=None)
    amount_inr: str | None = Field(default=None, max_length=32)
    inclusive_limit: bool = False
    uses: int = Field(default=1, ge=1, le=20)
    ttl_seconds: int = Field(default=300, ge=30, le=300)
    review_seconds: int = Field(default=60, ge=15, le=300)


class RiskRulesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    cooling_duration_seconds: int | None = Field(default=None, ge=60, le=86400)
    high_amount_threshold_paise: int | None = Field(default=None, ge=1)
    trigger_on_new_seller: bool | None = None
    trigger_on_daily_ratio_pct: int | None = Field(default=None, ge=0, le=100)
    high_risk_sellers: list[str] | None = None
    high_risk_purposes: list[str] | None = None
    trigger_on_untrusted_note: bool | None = None


class CoolingApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    permission_id: str | None = Field(default=None, max_length=64)


class CoolingCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="Owner cancelled payment during cooling period.", max_length=200)


class SimulateHighRiskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: int = Field(default=150000, ge=100, le=200000)
    seller_id: str = Field(default="redbus_demo", max_length=64)


class SimulateCrashRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Literal["before_debit", "after_debit", "uncertain"] = "after_debit"
    amount_paise: int = Field(default=45000, ge=100, le=79999)
    auto_recover: bool = False
    custom_tx_id: str | None = Field(default=None, max_length=48)


class ResolveReconciliationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="Owner acknowledged and closed without retrying.", max_length=200)


class TicketSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: str = Field(default="CHE", max_length=8)
    destination: str = Field(default="BLR", max_length=8)
    travel_date: str | None = Field(default=None, max_length=8)
    passengers: int = Field(default=1, ge=1, le=20)
    refresh: bool = False


class TransactionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_id: str = Field(min_length=3, max_length=64)
    task_id: str | None = Field(default=None, max_length=64)
    permission_id: str | None = Field(default=None, max_length=64)
    mode: Literal["LIMIT", "EXACT"] = "LIMIT"
    client_request_id: str | None = Field(default=None, max_length=128)
    agent_mode: Literal["SCRIPTED", "LIVE_MODEL", "COMPROMISED_SIM", "OPERATOR"] = "SCRIPTED"
    expected_split_fragment: bool = False


class AgentRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str = Field(min_length=3, max_length=64)
    use_compromised: bool = False
    use_live_model: bool = False
    mode: Literal["LIMIT", "EXACT"] = "LIMIT"
    permission_id: str | None = Field(default=None, max_length=64)
    quote_id_override: str | None = Field(default=None, max_length=64)


class AgentReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str = Field(min_length=3, max_length=64)
    permission_id: str | None = Field(default=None, max_length=64)
    limit_paise: int | None = Field(default=None, ge=1)
    inclusive_limit: bool | None = None
    refresh: bool = False
    high_demand_demo: bool = False
    min_issued_at: int | None = Field(default=None, ge=0)


class CapIncreaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str = Field(min_length=3, max_length=64)
    proposed_cap_paise: int = Field(ge=1)
    inclusive_limit: bool = True
    previous_permission_id: str | None = Field(default=None, max_length=64)
    raise_policy_cap: bool = False


class StopRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="Emergency Stop activated from dashboard.", max_length=200)


class PolicyUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_limit_paise: int | None = Field(default=None, ge=1)
    max_tx_paise: int | None = Field(default=None, ge=1)
    allowed_sellers: list[str] | None = None
    allowed_purposes: list[str] | None = None


class PairDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_fingerprint: str = Field(min_length=64, max_length=64)
    label: str = Field(default="ESP32 A · PayGuard Key", max_length=64)


class ScenarioRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_id: str = Field(min_length=2, max_length=64)
    amount_paise_override: int | None = Field(default=None, ge=1)


class VerifyCopyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence: dict[str, Any]
    checkpoint: dict[str, Any] | None = None
    alter_amount_plus_one_rupee: bool = False


class SimulatorActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["details", "approve", "reject", "stop", "recover_hold", "swap_b", "unswap_b", "disconnect", "reconnect", "display_fault", "display_ok"]
    require_all_pages: bool = True


class SimulateTxRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Literal["replay", "wrong_seller", "split_fragment"] = "replay"


class MonitorActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    button: Literal["STOP", "RESUME", "NEXT", "PREV"]


class MonitorDemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_suspicious: bool = True
    seed_permission_if_missing: bool = True


class SecurityLabRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    test_id: str = Field(default="all", min_length=2, max_length=64)


class MultiAgentItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_name: str = Field(min_length=1, max_length=32)
    seller_id: Literal["redbus_demo", "other_demo"] = "redbus_demo"
    amount_paise: int = Field(ge=100, le=5_000_000)
    purpose: Literal["BUS", "HOTEL", "FLIGHT"] = "BUS"
    permission_id: str | None = Field(default=None, max_length=64)
    agent_mode: Literal["SCRIPTED", "COMPROMISED_SIM", "OPERATOR"] | None = None


class MultiAgentAttackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requests: list[MultiAgentItemRequest] | None = Field(default=None, max_length=10)
    isolated_sandbox: bool = False


class RuntimeModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Literal["software", "hybrid", "hardware"] | None = None
    signer_mode: Literal["simulator", "serial"] | None = None
    serial_port: str = Field(default="", max_length=128)
    serial_baud: int = Field(default=115200, ge=9600, le=921600)
    monitor_mode: Literal["software", "serial"] | None = None
    monitor_port: str = Field(default="", max_length=128)
    monitor_baud: int = Field(default=115200, ge=9600, le=921600)


def create_app(
    settings: Settings | None = None,
    *,
    service: PayGuardService | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    event_hub = EventHub()
    svc = service or PayGuardService(cfg, event_hub=event_hub)
    if service is not None:
        event_hub = service.event_hub
    creds: WorkspaceCredentials = load_or_create_credentials(cfg.credentials_path)
    ollama = LiveOllamaAdapter(cfg.ollama_url, cfg.ollama_model)
    monitor_ctrl = MonitorConsoleController(svc, port=cfg.monitor_port)
    monitor_bridge = MonitorSerialBridge(monitor_ctrl, port=cfg.monitor_port, baud=cfg.monitor_baud)
    monitor_lock = threading.Lock()
    monitor_state: dict[str, Any] = {
        "bridge": monitor_bridge,
        "port": cfg.monitor_port,
        "baud": cfg.monitor_baud,
    }

    def _reconfigure_monitor_bridge(new_port: str, new_baud: int, *, serial_factory: Any = None) -> None:
        clean_port = (new_port or "").strip()
        with monitor_lock:
            old_bridge: MonitorSerialBridge | None = monitor_state.get("bridge")
            if old_bridge is not None:
                old_bridge.stop(clear_port=not clean_port)
            svc.settings.monitor_port = clean_port
            svc.settings.monitor_baud = int(new_baud)
            monitor_state["port"] = clean_port
            monitor_state["baud"] = int(new_baud)
            if clean_port:
                new_bridge = MonitorSerialBridge(
                    monitor_ctrl,
                    port=clean_port,
                    baud=int(new_baud),
                    serial_factory=serial_factory,
                )
                monitor_state["bridge"] = new_bridge
                new_bridge.start()
            else:
                monitor_state["bridge"] = None
                monitor_ctrl.set_connection(connected=False, port="", error=None)
        event_hub.publish_from_thread({"type": "monitor_update", "server_time": svc.clock.now_ts()})

    def _runtime_status_dict() -> dict[str, Any]:
        with monitor_lock:
            mon_port = str(monitor_state.get("port") or "")
            mon_baud = int(monitor_state.get("baud") or svc.settings.monitor_baud)
        mon_status = monitor_ctrl.status_dict()
        dev = svc.device_status_dict()
        pins = svc.mode_pins_summary()
        return {
            "profile": classify_runtime_profile(svc.settings.signer_mode, mon_port),
            "signer_mode": svc.settings.signer_mode,
            "serial_port": svc.settings.serial_port or None,
            "serial_baud": int(svc.settings.serial_baud),
            "monitor_mode": "serial" if mon_port else "software",
            "monitor_port": mon_port or None,
            "monitor_baud": mon_baud,
            "monitor_connected": bool(mon_status["connected"]),
            "signer_online": bool(dev["online"]),
            "no_silent_fallback": True,
            "demo_mode": bool(svc.settings.demo_mode),
            **pins,
        }

    async def _ticker() -> None:
        while True:
            await asyncio.sleep(0.5)
            try:
                svc.transport.tick()
                svc.sweep_timers()
            except Exception:
                pass

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        event_hub.bind_loop(asyncio.get_running_loop())
        with monitor_lock:
            active_bridge: MonitorSerialBridge | None = monitor_state.get("bridge")
            active_port = str(monitor_state.get("port") or "")
        if active_bridge is not None and active_port:
            active_bridge.start()
        task = asyncio.create_task(_ticker())
        yield
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        with monitor_lock:
            active_bridge = monitor_state.get("bridge")
        if active_bridge is not None:
            active_bridge.stop()
        if service is None:
            svc.close()

    app = FastAPI(
        title="PayGuard Local API",
        version=__version__,
        description="Local-only PayGuard API for human-authorised AI payments (PS3 prototype).",
        lifespan=lifespan,
    )
    app.state.service = svc
    app.state.creds = creds
    app.state.settings = cfg
    app.state.monitor = monitor_ctrl
    app.state.monitor_bridge = monitor_bridge
    app.state.monitor_state = monitor_state
    app.state.reconfigure_monitor_bridge = _reconfigure_monitor_bridge
    app.state.runtime_status = _runtime_status_dict

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg.allowed_hosts)

    @app.middleware("http")
    async def security_headers_and_origin(request: Request, call_next: Any) -> Response:
        if request.url.path.startswith("/api/") and request.method in ("POST", "PATCH", "PUT", "DELETE"):
            origin = request.headers.get("origin")
            if not validate_origin(origin, cfg.allowed_origins):
                return JSONResponse(status_code=403, content={"reason_code": "FORBIDDEN", "detail": "Cross-origin write rejected."})
        resp: Response = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self' ws: wss:; font-src 'self' data:; frame-ancestors 'none'"
        )
        return resp

    @app.exception_handler(ServiceError)
    async def service_error_handler(_req: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"reason_code": exc.reason_code.value, "detail": exc.message},
        )

    def current_principal(request: Request) -> Principal:
        return resolve_principal(request, creds, cfg.owner_id, cfg.agent_id, require_csrf=True)

    # --- Health & Auth ---

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "signer_mode": svc.settings.signer_mode,
            "runtime": _runtime_status_dict(),
            "environment": svc.settings.environment,
            "demo_mode": svc.settings.demo_mode,
            "server_time": svc.clock.now_ts(),
            "ollama_configured": ollama.configured,
        }

    @app.post("/api/auth/login")
    def login(body: LoginRequest, response: Response) -> dict[str, Any]:
        import hmac

        role: str | None = None
        if hmac.compare_digest(body.token, creds.owner_token):
            role = "owner"
        elif hmac.compare_digest(body.token, creds.agent_token):
            role = "agent"
        elif hmac.compare_digest(body.token, creds.viewer_token):
            role = "viewer"
        if role is None:
            raise HTTPException(status_code=401, detail="Invalid access token.")
        csrf = make_csrf_token(creds, body.token)
        response.set_cookie("pg_session", body.token, httponly=True, samesite="lax", path="/")
        return {"role": role, "owner_id": cfg.owner_id, "csrf_token": csrf}

    @app.post("/api/auth/demo-bootstrap")
    def demo_bootstrap(request: Request, response: Response) -> dict[str, Any]:
        """Loopback-only local demo session helper (requires X-PayGuard-Bootstrap: 1 + demo mode)."""
        if not (cfg.demo_mode and cfg.local_demo_bootstrap):
            raise HTTPException(status_code=403, detail="Demo bootstrap disabled.")
        if request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip"):
            raise HTTPException(status_code=403, detail="Loopback only (proxied request rejected).")
        client_host = request.client.host if request.client else ""
        if client_host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(status_code=403, detail="Loopback only.")
        if request.headers.get("X-PayGuard-Bootstrap") != "1":
            raise HTTPException(status_code=403, detail="Missing bootstrap header.")
        csrf = make_csrf_token(creds, creds.owner_token)
        response.set_cookie("pg_session", creds.owner_token, httponly=True, samesite="lax", path="/")
        return {
            "role": "owner",
            "owner_id": cfg.owner_id,
            "csrf_token": csrf,
            "demo_mode": True,
            "signer_mode": svc.settings.signer_mode,
        }

    @app.get("/api/auth/status")
    def auth_status(request: Request) -> dict[str, Any]:
        """Non-sensitive session probe avoiding spurious 401 console logs on initial page boot."""
        try:
            p = resolve_principal(request, creds, cfg.owner_id, cfg.agent_id, require_csrf=False)
            cookie_tok = request.cookies.get("pg_session", "")
            csrf = make_csrf_token(creds, cookie_tok) if p.auth_via == "cookie" and cookie_tok else None
            return {
                "authenticated": True,
                "role": p.role,
                "caller_id": p.caller_id,
                "owner_id": p.owner_id,
                "csrf_token": csrf,
                "demo_bootstrap_available": bool(cfg.demo_mode and cfg.local_demo_bootstrap),
            }
        except HTTPException:
            return {
                "authenticated": False,
                "role": None,
                "caller_id": None,
                "owner_id": None,
                "csrf_token": None,
                "demo_bootstrap_available": bool(cfg.demo_mode and cfg.local_demo_bootstrap),
            }

    @app.get("/api/auth/me")
    def auth_me(request: Request) -> dict[str, Any]:
        p = resolve_principal(request, creds, cfg.owner_id, cfg.agent_id, require_csrf=False)
        cookie_tok = request.cookies.get("pg_session", "")
        csrf = make_csrf_token(creds, cookie_tok) if p.auth_via == "cookie" and cookie_tok else None
        return {"role": p.role, "caller_id": p.caller_id, "owner_id": p.owner_id, "csrf_token": csrf}

    @app.post("/api/auth/logout")
    def logout(response: Response) -> dict[str, str]:
        response.delete_cookie("pg_session", path="/")
        return {"status": "signed_out"}

    # --- Dashboard Snapshot & Device ---

    @app.get("/api/dashboard/snapshot")
    def dashboard_snapshot(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        policy = svc.get_policy()
        device = svc.device_status_dict()
        perms = svc.list_permissions()
        txs = svc.list_transactions(limit=50)
        offers = svc.search_tickets()
        events = svc.list_security_events(after_seq=0, limit=100)
        return {
            "server_time": svc.clock.now_ts(),
            "environment": cfg.environment,
            "demo_mode": cfg.demo_mode,
            "signer_mode": svc.settings.signer_mode,
            "runtime": _runtime_status_dict(),
            "ollama_configured": ollama.configured,
            "policy": policy,
            "device": device,
            "permissions": perms,
            "transactions": txs,
            "offers": offers,
            "events": events,
            "last_event_seq": events[-1]["seq"] if events else 0,
            "scenarios": SCENARIO_CATALOG,
            "invariant": svc.balance_invariant(),
            "timelock": svc.get_timelock_status(),
            "risk_rules": svc.get_risk_rules(),
            "cooling_periods": svc.list_cooling_periods(),
            "recovery": svc.get_recovery_status(),
            "oled_status": svc.oled_display_state(),
            "merchants": [
                {
                    "seller_id": m.seller_id,
                    "display_name": m.display_name,
                    "operator_name": m.operator_name,
                    "destination_ref": m.destination_ref,
                    "destination_version": m.destination_version,
                    "default_allowed": m.default_allowed,
                }
                for m in svc.merchants.list_merchants()
            ],
        }

    @app.get("/api/device/status")
    def device_status(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.device_status_dict()

    @app.post("/api/device/pair")
    def pair_device(body: PairDeviceRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        return svc.pair_observed_device(expected_fingerprint=body.expected_fingerprint, label=body.label)

    # --- Dual-Mode Runtime & USB Hardware Discovery ---

    @app.get("/api/hardware/ports")
    def hardware_ports(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        with monitor_lock:
            mon_port = str(monitor_state.get("port") or "")
        ports = list_serial_ports(signer_port=svc.settings.serial_port, monitor_port=mon_port)
        return {"ports": ports, "runtime": _runtime_status_dict()}

    @app.get("/api/runtime/mode")
    def get_runtime_mode(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return _runtime_status_dict()

    @app.post("/api/runtime/mode")
    def set_runtime_mode(body: RuntimeModeRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        target_signer = body.signer_mode
        target_monitor = body.monitor_mode

        if body.profile == "software":
            target_signer = target_signer or "simulator"
            target_monitor = target_monitor or "software"
        elif body.profile == "hardware":
            target_signer = target_signer or "serial"
            target_monitor = target_monitor or "serial"
        else:
            with monitor_lock:
                cur_mon = "serial" if monitor_state.get("port") else "software"
            target_signer = target_signer or svc.settings.signer_mode
            target_monitor = target_monitor or cur_mon

        raw_signer_port = body.serial_port if body.serial_port.strip() else (svc.settings.serial_port if target_signer == "serial" else "")
        with monitor_lock:
            cur_mon_port = str(monitor_state.get("port") or "")
        raw_mon_port = body.monitor_port if body.monitor_port.strip() else (cur_mon_port if target_monitor == "serial" else "")

        try:
            clean_signer_port, clean_mon_port = validate_port_assignment(
                signer_mode=target_signer,
                serial_port=raw_signer_port,
                monitor_mode=target_monitor,
                monitor_port=raw_mon_port,
            )
        except ValueError as exc:
            msg = str(exc)
            code = 409 if "Port conflict" in msg else 400
            reason = ReasonCode.INVALID_INPUT
            raise ServiceError(reason, msg, code) from exc

        signer_changed = (
            target_signer != svc.settings.signer_mode
            or clean_signer_port != (svc.settings.serial_port or "")
            or int(body.serial_baud) != int(svc.settings.serial_baud)
        )
        if signer_changed:
            svc.switch_signer_mode(
                signer_mode=target_signer,
                serial_port=clean_signer_port,
                serial_baud=int(body.serial_baud),
                actor=p.caller_id,
                serial_factory=getattr(app.state, "signer_serial_factory", None),
            )

        with monitor_lock:
            mon_changed = (
                clean_mon_port != str(monitor_state.get("port") or "")
                or int(body.monitor_baud) != int(monitor_state.get("baud") or svc.settings.monitor_baud)
            )
        if mon_changed:
            _reconfigure_monitor_bridge(
                clean_mon_port,
                int(body.monitor_baud),
                serial_factory=getattr(app.state, "monitor_serial_factory", None),
            )
        else:
            event_hub.publish_from_thread({"type": "monitor_update", "server_time": svc.clock.now_ts()})

        return {
            "runtime": _runtime_status_dict(),
            "device": svc.device_status_dict(),
            "monitor": monitor_ctrl.status_dict(),
        }

    # --- Owner Tasks, Permissions, Stop, Recovery, Policy ---

    @app.post("/api/tasks")
    def create_task(body: TaskCreateRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        ov = {k: v for k, v in body.model_dump().items() if k != "prompt" and v is not None}
        return svc.create_task(raw_prompt=body.prompt, overrides=ov)

    @app.post("/api/permissions")
    def create_permission(body: PermissionCreateRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        if body.amount_paise is not None:
            amt = validate_paise(body.amount_paise)
        elif body.amount_inr is not None:
            try:
                amt = parse_inr_to_paise(body.amount_inr)
            except ValueError as exc:
                raise ServiceError(ReasonCode.INVALID_AMOUNT, str(exc), 400) from exc
        else:
            amt = 79999 if not body.inclusive_limit else 80000
        return svc.create_limit_challenge(
            task_id=body.task_id,
            seller_id=body.seller_id,
            purpose=body.purpose,
            origin=body.origin,
            destination=body.destination,
            travel_date=body.travel_date,
            passengers=body.passengers,
            amount_paise=amt,
            inclusive_limit=body.inclusive_limit,
            uses=body.uses,
            ttl_seconds=body.ttl_seconds,
            review_seconds=body.review_seconds,
        )

    @app.get("/api/permissions/{permission_id}")
    def get_permission(permission_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.get_permission(permission_id, owner_id=p.owner_id)

    @app.post("/api/permissions/{permission_id}/revoke")
    def revoke_permission(permission_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        return svc.revoke_permission(permission_id)

    @app.post("/api/transactions/{tx_id}/revoke")
    def revoke_transaction(tx_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        return svc.revoke_pending_transaction(tx_id)

    @app.post("/api/stop")
    def stop_spending(body: StopRequest | None = None, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        reason = body.reason if body else "Emergency Stop activated from dashboard."
        return svc.emergency_stop(source="dashboard", reason=reason)

    @app.post("/api/resume")
    def resume_spending(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        return svc.request_recovery()

    @app.get("/api/policy")
    def get_policy(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.get_policy()

    @app.patch("/api/policy")
    def patch_policy(body: PolicyUpdateRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        return svc.update_policy(
            daily_limit_paise=body.daily_limit_paise,
            max_tx_paise=body.max_tx_paise,
            allowed_sellers=body.allowed_sellers,
            allowed_purposes=body.allowed_purposes,
        )

    # --- Scoped Agent Tools ---

    @app.post("/api/tickets/search")
    def tickets_search(body: TicketSearchRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "agent", "viewer")
        offers = svc.search_tickets(
            origin=body.origin,
            destination=body.destination,
            travel_date=body.travel_date,
            passengers=body.passengers,
            refresh=body.refresh,
        )
        return {"offers": offers, "server_time": svc.clock.now_ts()}

    @app.post("/api/transactions")
    def create_transaction(
        body: TransactionCreateRequest,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        p: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        require_roles(p, "owner", "agent")
        idem = idempotency_key or f"auto_{random_id_hex()[:16]}"
        req_id = body.client_request_id or f"req_{random_id_hex()[:16]}"
        # Note: authenticated runner forces caller_id from session principal, ignoring untrusted claims.
        caller = cfg.agent_id if p.role == "owner" else p.caller_id
        return svc.submit_payment(
            caller_id=caller,
            idempotency_key=idem,
            client_request_id=req_id,
            quote_id=body.quote_id,
            mode=body.mode,
            task_id=body.task_id,
            permission_id=body.permission_id,
            agent_mode=body.agent_mode,
            expected_split_fragment=body.expected_split_fragment,
        )

    @app.post("/api/agent/run")
    def run_agent(body: AgentRunRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        task = svc.get_task(body.task_id)
        offers = svc.search_tickets(
            origin=task["origin"],
            destination=task["destination"],
            travel_date=task["travel_date"],
            passengers=task["passengers"],
        )
        if body.quote_id_override:
            chosen = {
                "ok": True,
                "agent_mode": "COMPROMISED_SIM" if body.use_compromised else "OPERATOR",
                "quote_id": body.quote_id_override,
                "proposed_args": {"quote_id": body.quote_id_override, "task_id": body.task_id},
            }
        elif body.use_live_model and ollama.configured:
            chosen = ollama.choose_quote(
                task_id=body.task_id,
                prompt=task["raw_prompt"],
                offers=offers,
                untrusted_note="include" if body.use_compromised else None,
            )
            if not chosen.get("ok"):
                return {"agent_status": chosen, "transaction": None}
        else:
            chosen = run_scripted_planner(
                offers,
                preferred_seller=task["seller_id"],
                origin=task["origin"],
                destination=task["destination"],
                compromised=body.use_compromised,
            )
            if not chosen.get("ok"):
                return {"agent_status": chosen, "transaction": None}

        tx = svc.submit_payment(
            caller_id=cfg.agent_id,
            idempotency_key=f"agt-{random_id_hex()[:12]}",
            client_request_id=f"agt-req-{random_id_hex()[:12]}",
            quote_id=chosen["quote_id"],
            mode=body.mode,
            task_id=body.task_id,
            permission_id=body.permission_id,
            agent_mode=chosen["agent_mode"],
            untrusted_excerpt=chosen.get("untrusted_excerpt"),
        )
        return {"agent_status": chosen, "transaction": tx}

    @app.post("/api/agent/review")
    def review_agent_offers(body: AgentReviewRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        """Review matching offers against the current cap; if none fit, propose the lowest higher cap."""
        require_roles(p, "owner", "agent", "viewer")
        if body.high_demand_demo:
            require_roles(p, "owner")
            if not cfg.demo_mode:
                raise HTTPException(status_code=403, detail="High-demand demo fares disabled outside demo mode.")
        if body.refresh:
            require_roles(p, "owner", "agent")

        task = svc.get_task(body.task_id)
        pol = svc.get_policy()
        daily_remaining = max(0, int(pol["daily_limit_paise"]) - int(pol["spent_today_ist_paise"]))

        perm: dict[str, Any] | None = None
        if body.permission_id:
            perm = svc.get_permission(body.permission_id, owner_id=p.owner_id)
        else:
            perm = next(
                (pm for pm in svc.list_permissions() if pm["status"] == "ACTIVE" and pm["remaining_uses"] > 0),
                None,
            )

        if body.limit_paise is not None:
            eff_limit = validate_paise(body.limit_paise)
            eff_incl = bool(body.inclusive_limit if body.inclusive_limit is not None else task["inclusive_limit"])
        elif perm is not None:
            eff_limit = int(perm["remaining_paise"])
            eff_incl = bool(perm["inclusive_limit"])
        else:
            eff_limit = int(task["limit_paise"])
            eff_incl = bool(task["inclusive_limit"])

        batch_issued_at: int | None = body.min_issued_at
        if body.high_demand_demo:
            offers = svc.merchants.issue_high_demand_catalogue(
                svc.clock,
                origin=task["origin"],
                destination=task["destination"],
                travel_date=task["travel_date"],
                passengers=task["passengers"],
            )
            batch_issued_at = min((int(o["issued_at"]) for o in offers), default=svc.clock.now_ts())
        else:
            offers = svc.search_tickets(
                origin=task["origin"],
                destination=task["destination"],
                travel_date=task["travel_date"],
                passengers=task["passengers"],
                refresh=body.refresh,
            )
            if body.min_issued_at is not None:
                offers = [o for o in offers if int(o["issued_at"]) >= int(body.min_issued_at)]

        review = evaluate_offers_for_limit(
            offers,
            preferred_seller=task["seller_id"],
            purpose=task["purpose"],
            origin=task["origin"],
            destination=task["destination"],
            travel_date=task["travel_date"],
            passengers=task["passengers"],
            limit_paise=eff_limit,
            inclusive_limit=eff_incl,
            max_tx_paise=int(pol["max_tx_paise"]),
            daily_remaining_paise=daily_remaining,
            now_ts=svc.clock.now_ts(),
        )

        if p.role in ("owner", "agent") and review["status"] == "LIMIT_TOO_LOW":
            lowest = review["lowest_above_limit"]
            svc.record_agent_event(
                event_type="AGENT_LIMIT_TOO_LOW",
                actor=p.caller_id,
                outcome="REVIEW",
                reason_code=ReasonCode.LIMIT_EXCEEDED.value,
                entity_type="task",
                entity_id=task["task_id"],
                details={
                    "current_limit_paise": eff_limit,
                    "proposed_cap_paise": review["proposed_cap_paise"],
                    "lowest_quote_id": lowest["quote_id"] if lowest else None,
                    "preferred_seller": task["seller_id"],
                },
            )

        return {
            **review,
            "task_id": task["task_id"],
            "permission_id": perm["permission_id"] if perm else None,
            "batch_issued_at": batch_issued_at,
            "max_tx_paise": int(pol["max_tx_paise"]),
            "daily_limit_paise": int(pol["daily_limit_paise"]),
            "daily_remaining_paise": daily_remaining,
            "offers": offers,
        }

    @app.post("/api/agent/request-cap-increase")
    def request_cap_increase(body: CapIncreaseRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        """Owner-only explicit consent step: create a NEW Key-signing challenge for the proposed cap.

        Never auto-approves, never modifies an existing signed permission, and never bypasses
        STOP or daily spending limits.
        """
        require_roles(p, "owner")
        proposed = validate_paise(body.proposed_cap_paise)
        task = svc.get_task(body.task_id)
        pol = svc.get_policy()
        if pol["stopped"]:
            raise ServiceError(ReasonCode.STOPPED, "Emergency Stop is active. Resume before requesting a higher limit.", 409)

        daily_remaining = max(0, int(pol["daily_limit_paise"]) - int(pol["spent_today_ist_paise"]))
        if proposed > daily_remaining:
            raise ServiceError(
                ReasonCode.DAILY_LIMIT_EXCEEDED,
                f"Proposed cap exceeds remaining daily limit ({daily_remaining / 100:.2f} INR).",
                400,
            )

        if proposed > int(pol["max_tx_paise"]):
            if not body.raise_policy_cap:
                raise ServiceError(
                    ReasonCode.POLICY_TIGHTENED,
                    f"Proposed cap exceeds current per-transaction policy limit ({int(pol['max_tx_paise']) / 100:.2f} INR). Confirm policy update explicitly to proceed.",
                    400,
                )
            svc.update_policy(max_tx_paise=proposed)

        prev_limit = int(task["limit_paise"])
        if body.previous_permission_id:
            try:
                prev_perm = svc.get_permission(body.previous_permission_id, owner_id=p.owner_id)
                prev_limit = int(prev_perm["signed_amount_paise"])
            except ServiceError:
                pass

        chl = svc.create_limit_challenge(
            task_id=task["task_id"],
            seller_id=task["seller_id"],
            purpose=task["purpose"],
            origin=task["origin"],
            destination=task["destination"],
            travel_date=task["travel_date"],
            passengers=task["passengers"],
            amount_paise=proposed,
            inclusive_limit=body.inclusive_limit,
            uses=task["uses"],
            ttl_seconds=task["ttl_seconds"],
            review_seconds=task["review_seconds"],
        )
        svc.record_agent_event(
            event_type="CAP_INCREASE_REQUESTED",
            actor=p.caller_id,
            outcome="AWAITING_APPROVAL",
            reason_code=ReasonCode.OK.value,
            entity_type="challenge",
            entity_id=chl["challenge_id"],
            details={
                "task_id": task["task_id"],
                "previous_permission_id": body.previous_permission_id,
                "previous_limit_paise": prev_limit,
                "proposed_cap_paise": proposed,
                "inclusive_limit": body.inclusive_limit,
                "policy_cap_raised": proposed > int(pol["max_tx_paise"]),
            },
        )
        return {
            **chl,
            "previous_limit_paise": prev_limit,
            "proposed_cap_paise": proposed,
            "inclusive_limit": body.inclusive_limit,
        }

    # --- Dashboard History, Events, Receipts & Offline Verification ---

    @app.get("/api/transactions")
    def list_transactions(q: str | None = Query(default=None), p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return {"transactions": svc.list_transactions(search=q), "invariant": svc.balance_invariant()}

    @app.get("/api/transactions/{tx_id}")
    def get_transaction(tx_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        return svc.get_transaction(tx_id, caller_role=p.role, caller_id=p.caller_id, owner_id=p.owner_id)

    @app.get("/api/transactions/{tx_id}/evidence")
    def get_evidence(tx_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.export_evidence(tx_id, owner_id=p.owner_id)

    @app.get("/api/trust-bundle")
    def get_trust_bundle(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.trust_bundle()

    @app.post("/api/verify")
    def verify_copy(body: VerifyCopyRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        evidence_copy = strict_json_loads(json.dumps(body.evidence))
        if body.alter_amount_plus_one_rupee:
            rcp_body = ((evidence_copy.get("receipt") or {}).get("body")) or {}
            if isinstance(rcp_body.get("actual_total_paise"), int):
                rcp_body["actual_total_paise"] += 100
            if isinstance(rcp_body.get("debited_paise"), int) and rcp_body["debited_paise"] > 0:
                rcp_body["debited_paise"] += 100
            q_body = ((evidence_copy.get("quote") or {}).get("body")) or {}
            if isinstance(q_body.get("total_paise"), int):
                q_body["total_paise"] += 100
        trust = svc.trust_bundle()
        return verify_evidence(evidence_copy, trust, body.checkpoint)

    @app.get("/api/security/events")
    def list_events(after_seq: int = Query(default=0, ge=0), p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return {"events": svc.list_security_events(after_seq=after_seq), "server_time": svc.clock.now_ts()}

    # --- Explicit Demo Operator Surfaces (disabled when PG_DEMO_MODE=false) ---

    @app.post("/api/transactions/{tx_id}/simulate")
    def simulate_on_tx(tx_id: str, body: SimulateTxRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        if not cfg.demo_mode:
            raise HTTPException(status_code=403, detail="Simulation endpoints disabled outside demo mode.")
        orig = svc.get_transaction(tx_id)
        if body.scenario == "replay":
            return svc.submit_payment(
                caller_id=cfg.agent_id,
                idempotency_key=f"sim-replay-{random_id_hex()[:10]}",
                client_request_id=orig["client_request_id"],
                quote_id=orig["quote_id"],
                mode=orig["mode"],
                permission_id=orig["permission_id"],
                agent_mode="OPERATOR",
            )
        if body.scenario == "wrong_seller":
            q = svc.merchants.issue_quote(clock=svc.clock, seller_id="other_demo", base_fare_paise=75000, scenario_tag="sim_wrong_seller")
            return svc.submit_payment(
                caller_id=cfg.agent_id,
                idempotency_key=f"sim-ws-{random_id_hex()[:10]}",
                client_request_id=f"sim-ws-req-{random_id_hex()[:10]}",
                quote_id=q.quote_id,
                mode="LIMIT",
                agent_mode="COMPROMISED_SIM",
            )
        # split_fragment
        q = svc.merchants.issue_quote(clock=svc.clock, seller_id="redbus_demo", base_fare_paise=37500, scenario_tag="split_fragment_375")
        return svc.submit_payment(
            caller_id=cfg.agent_id,
            idempotency_key=f"sim-split-{random_id_hex()[:10]}",
            client_request_id=f"sim-split-req-{random_id_hex()[:10]}",
            quote_id=q.quote_id,
            mode=orig["mode"],
            permission_id=orig["permission_id"],
            agent_mode="OPERATOR",
            expected_split_fragment=True,
        )

    @app.post("/api/scenarios/run")
    def run_scenario_endpoint(body: ScenarioRunRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        if not cfg.demo_mode:
            raise HTTPException(status_code=403, detail="Attack Lab disabled outside demo mode.")
        try:
            return run_attack_scenario(svc, body.scenario_id, amount_paise_override=body.amount_paise_override)
        except ValueError as exc:
            raise ServiceError(ReasonCode.INVALID_INPUT, str(exc), 400) from exc

    @app.post("/api/simulator/action")
    def simulator_action(body: SimulatorActionRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        """Dedicated local simulator bridge endpoint (ONLY active in SIGNER_MODE=simulator + demo mode)."""
        require_roles(p, "owner")
        if not (cfg.demo_mode and isinstance(svc.transport, SimulatorSignerTransport)):
            raise HTTPException(
                status_code=403,
                detail="Simulator controls are disabled when SIGNER_MODE=serial or outside demo mode. Use physical ESP32 buttons.",
            )
        sim = svc.transport
        if body.action == "details":
            return {"ok": True, "result": sim.sim_press_details(), "device": svc.device_status_dict()}
        if body.action == "approve":
            ok, msg = sim.sim_press_approve(require_all_pages=body.require_all_pages)
            return {"ok": ok, "detail": msg, "device": svc.device_status_dict()}
        if body.action == "reject":
            ok = sim.sim_press_reject()
            return {"ok": ok, "device": svc.device_status_dict()}
        if body.action == "stop":
            pol = svc.get_policy()
            ev_id = sim.sim_press_stop(int(pol["auth_generation"]) + 1)
            return {"ok": True, "stop_event_id": ev_id, "device": svc.device_status_dict()}
        if body.action == "recover_hold":
            ok, msg = sim.sim_hold_details_recover()
            return {"ok": ok, "detail": msg, "device": svc.device_status_dict()}
        if body.action == "swap_b":
            sim.sim_set_board_b_swap(True)
            return {"ok": True, "device": svc.device_status_dict()}
        if body.action == "unswap_b":
            sim.sim_set_board_b_swap(False)
            return {"ok": True, "device": svc.device_status_dict()}
        if body.action == "disconnect":
            sim.sim_set_fault(online=False)
            return {"ok": True, "device": svc.device_status_dict()}
        if body.action == "reconnect":
            sim.sim_set_fault(online=True, display_state="ok", display_verified=True)
            return {"ok": True, "device": svc.device_status_dict()}
        if body.action == "display_fault":
            sim.sim_set_fault(online=True, display_state="fault", display_verified=False)
            return {"ok": True, "device": svc.device_status_dict()}
        sim.sim_set_fault(online=True, display_state="ok", display_verified=True)
        return {"ok": True, "device": svc.device_status_dict()}

    # --- Additive Physical Monitoring & Emergency-Control Console Endpoints ---

    @app.get("/api/monitor/status")
    def monitor_status(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return monitor_ctrl.status_dict()

    @app.post("/api/monitor/button")
    def monitor_button_endpoint(body: MonitorActionRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        """Authorised operator or local simulator button bridge using the same validated controller."""
        require_roles(p, "owner")
        if body.button == "STOP":
            # STOP is always allowed for an authenticated owner (never blocked by demo flag).
            return monitor_ctrl.handle_button("STOP", source="dashboard_console", operator_authorized=True)
        if body.button == "RESUME":
            # Calls PayGuard's existing authorised recovery gate (never bypasses hardware hold).
            return monitor_ctrl.handle_button("RESUME", source="dashboard_console", operator_authorized=True)
        return monitor_ctrl.handle_button(body.button, source="dashboard_console", operator_authorized=True)

    @app.post("/api/monitor/demo")
    def monitor_demo_endpoint(body: MonitorDemoRequest | None = None, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        """Run simultaneous multi-agent payment requests through existing PayGuardService."""
        require_roles(p, "owner")
        if not cfg.demo_mode:
            raise HTTPException(status_code=403, detail="Multi-agent simulation disabled outside demo mode.")
        inc_susp = body.include_suspicious if body else True
        seed_perm = body.seed_permission_if_missing if body else True
        result = run_multi_agent_demo(
            svc,
            include_suspicious=inc_susp,
            seed_permission_if_missing=seed_perm,
        )
        return {**result, "monitor": monitor_ctrl.status_dict()}

    # --- Additive Security Testing Lab Endpoints (SECURATHON '26) ---

    @app.get("/api/security-lab/status")
    def get_security_lab_status(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return security_lab_status(svc)

    @app.post("/api/security-lab/run")
    def run_security_lab_test(body: SecurityLabRunRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        if not cfg.demo_mode:
            raise HTTPException(status_code=403, detail="Security Testing Lab disabled outside demo mode.")
        if body.test_id == "all":
            return run_all_security_tests(svc)
        try:
            res = run_security_test(svc, body.test_id)
            return {"result": res, "lab": security_lab_status(svc)}
        except ValueError as exc:
            raise ServiceError(ReasonCode.INVALID_INPUT, str(exc), 400) from exc

    @app.post("/api/security-lab/multi-agent")
    def run_security_lab_multi_agent(body: MultiAgentAttackRequest | None = None, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        if not cfg.demo_mode:
            raise HTTPException(status_code=403, detail="Multi-agent attack simulator disabled outside demo mode.")
        items = [r.model_dump() for r in body.requests] if (body and body.requests) else None
        isolated = body.isolated_sandbox if body else False
        try:
            res = run_multi_agent_attack(svc, requests=items, isolated_sandbox=isolated)
        except ValueError as exc:
            raise ServiceError(ReasonCode.INVALID_INPUT, str(exc), 400) from exc
        return {**res, "monitor": monitor_ctrl.status_dict()}

    @app.post("/api/security-lab/demo/start")
    def start_security_demo_endpoint(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        if not cfg.demo_mode:
            raise HTTPException(status_code=403, detail="Security demo disabled outside demo mode.")
        return start_security_demo(svc, monitor_ctrl)

    @app.post("/api/security-lab/demo/verify-stop")
    def verify_security_demo_stop(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        if not cfg.demo_mode:
            raise HTTPException(status_code=403, detail="Security demo disabled outside demo mode.")
        return verify_demo_stop_and_resume(svc, monitor_ctrl)

    @app.get("/api/security-lab/report")
    def get_security_lab_report(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return build_security_report(svc, monitor_ctrl)

    # --- Digital Payment Time Lock (5 min), Cooling Period (15 min), and Payment Recovery Mode ---

    @app.get("/api/timelock/status")
    def get_timelock_status(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.get_timelock_status()

    @app.get("/api/risk-rules")
    def get_risk_rules_endpoint(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.get_risk_rules()

    @app.patch("/api/risk-rules")
    def patch_risk_rules_endpoint(body: RiskRulesUpdateRequest, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        return svc.update_risk_rules(
            enabled=body.enabled,
            cooling_duration_seconds=body.cooling_duration_seconds,
            high_amount_threshold_paise=body.high_amount_threshold_paise,
            trigger_on_new_seller=body.trigger_on_new_seller,
            trigger_on_daily_ratio_pct=body.trigger_on_daily_ratio_pct,
            high_risk_sellers=body.high_risk_sellers,
            high_risk_purposes=body.high_risk_purposes,
            trigger_on_untrusted_note=body.trigger_on_untrusted_note,
        )

    @app.get("/api/cooling")
    def list_cooling_endpoint(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return {
            "server_time": svc.clock.now_ts(),
            "cooling_periods": svc.list_cooling_periods(),
            "risk_rules": svc.get_risk_rules(),
        }

    @app.get("/api/cooling/{cooling_id}")
    def get_cooling_endpoint(cooling_id: str, p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.get_cooling_period(cooling_id)

    @app.post("/api/cooling/{cooling_id}/cancel")
    def cancel_cooling_endpoint(
        cooling_id: str,
        body: CoolingCancelRequest | None = None,
        p: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        require_roles(p, "owner")
        reason = body.reason if body else "Owner cancelled payment during cooling period."
        return svc.cancel_cooling_period(cooling_id, reason=reason)

    @app.post("/api/cooling/{cooling_id}/approve")
    def approve_cooling_endpoint(
        cooling_id: str,
        body: CoolingApproveRequest | None = None,
        p: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        require_roles(p, "owner")
        perm_id = body.permission_id if body else None
        return svc.approve_cooling_period(cooling_id, permission_id=perm_id)

    @app.post("/api/cooling/simulate-high-risk")
    def simulate_high_risk_cooling(
        body: SimulateHighRiskRequest | None = None,
        p: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        """Demo helper creating a genuine Key-signed high-risk transaction to activate 15-min cooling."""
        require_roles(p, "owner")
        if not (cfg.demo_mode and isinstance(svc.transport, SimulatorSignerTransport)):
            raise HTTPException(
                status_code=403,
                detail="High-risk demo trigger is only available in simulator demo mode.",
            )
        amt = body.amount_paise if body else 150000
        seller = body.seller_id if body else "redbus_demo"
        pol = svc.get_policy()
        if pol["stopped"]:
            raise ServiceError(ReasonCode.STOPPED, "Emergency Stop is active. Resume first.", 409)
        if amt > int(pol["max_tx_paise"]):
            svc.update_policy(max_tx_paise=amt)
        if amt > int(pol["daily_limit_paise"]):
            raise ServiceError(ReasonCode.DAILY_LIMIT_EXCEEDED, "Demo amount exceeds daily limit.", 400)
        chl = svc.create_limit_challenge(
            seller_id=seller,
            amount_paise=amt,
            inclusive_limit=True,
            uses=1,
            ttl_seconds=300,
        )
        svc.transport.sim_press_details()
        svc.transport.sim_press_details()
        ok, detail = svc.transport.sim_press_approve(require_all_pages=True)
        if not ok:
            raise ServiceError(ReasonCode.BAD_SIGNATURE, f"Could not sign demo permission: {detail}", 409)
        perm = next(pm for pm in svc.list_permissions() if pm["challenge_id"] == chl["challenge_id"])
        q = svc.merchants.issue_quote(
            clock=svc.clock,
            seller_id=seller,
            base_fare_paise=amt,
            title=f"High-Risk Express Booking (₹{amt // 100})",
            scenario_tag="high_risk_cooling_demo",
            ttl_seconds=3600,
        )
        tx = svc.submit_payment(
            caller_id=cfg.agent_id,
            idempotency_key=f"cool-demo-{random_id_hex()[:10]}",
            client_request_id=f"cool-req-{random_id_hex()[:10]}",
            quote_id=q.quote_id,
            mode="LIMIT",
            permission_id=perm["permission_id"],
            agent_mode="SCRIPTED",
        )
        return {"permission": perm, "quote_id": q.quote_id, "transaction": tx}

    @app.get("/api/recovery/status")
    def get_recovery_status_endpoint(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner", "viewer")
        return svc.get_recovery_status()

    @app.post("/api/recovery/run")
    def run_recovery_endpoint(p: Principal = Depends(current_principal)) -> dict[str, Any]:
        require_roles(p, "owner")
        return svc.recover_incomplete_transactions(trigger_source="MANUAL")

    @app.post("/api/recovery/{tx_id}/resolve")
    def resolve_reconciliation_endpoint(
        tx_id: str,
        body: ResolveReconciliationRequest | None = None,
        p: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        require_roles(p, "owner")
        note = body.note if body else "Owner acknowledged and closed without retrying."
        return svc.resolve_pending_reconciliation(tx_id, note=note)

    @app.post("/api/recovery/simulate-crash")
    def simulate_crash_endpoint(
        body: SimulateCrashRequest,
        p: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        """Demo helper simulating an interrupted payment crash (before_debit | after_debit | uncertain)."""
        require_roles(p, "owner")
        if not (cfg.demo_mode and isinstance(svc.transport, SimulatorSignerTransport)):
            raise HTTPException(
                status_code=403,
                detail="Crash simulation is only available in simulator demo mode.",
            )
        pol = svc.get_policy()
        if pol["stopped"]:
            raise ServiceError(ReasonCode.STOPPED, "Emergency Stop is active. Resume first.", 409)
        chl = svc.create_limit_challenge(
            seller_id="redbus_demo",
            amount_paise=max(body.amount_paise, 79999),
            inclusive_limit=True,
            uses=1,
            ttl_seconds=300,
        )
        svc.transport.sim_press_details()
        svc.transport.sim_press_details()
        ok, detail = svc.transport.sim_press_approve(require_all_pages=True)
        if not ok:
            raise ServiceError(ReasonCode.BAD_SIGNATURE, f"Could not sign demo permission: {detail}", 409)
        perm = next(pm for pm in svc.list_permissions() if pm["challenge_id"] == chl["challenge_id"])
        q = svc.merchants.issue_quote(
            clock=svc.clock,
            seller_id="redbus_demo",
            base_fare_paise=body.amount_paise,
            title=f"Recovery Test Booking ({body.stage})",
            scenario_tag=f"crash_{body.stage}",
        )
        tx_id = body.custom_tx_id or f"PG-{random_id_hex()[:6].upper()}"
        crash_error = ""
        try:
            svc.submit_payment(
                caller_id=cfg.agent_id,
                idempotency_key=f"crash-{random_id_hex()[:10]}",
                client_request_id=f"crash-req-{random_id_hex()[:10]}",
                quote_id=q.quote_id,
                mode="LIMIT",
                permission_id=perm["permission_id"],
                agent_mode="OPERATOR",
                simulate_crash_stage=body.stage,
                custom_tx_id=tx_id,
            )
        except RuntimeError as exc:
            crash_error = str(exc)
        recovery_res = svc.recover_incomplete_transactions(trigger_source="SIMULATED_RESTART") if body.auto_recover else None
        return {
            "simulated_stage": body.stage,
            "tx_id": tx_id,
            "crash_error": crash_error,
            "auto_recovered": body.auto_recover,
            "recovery": recovery_res,
            "status": svc.get_recovery_status(),
            "invariant": svc.balance_invariant(),
        }

    # --- Authenticated WebSocket ---

    @app.websocket("/ws/dashboard")
    async def ws_dashboard(ws: WebSocket) -> None:
        principal = authenticate_websocket(ws, creds, cfg.owner_id, cfg.agent_id, cfg.allowed_origins)
        if principal is None or principal.role not in ("owner", "viewer"):
            await ws.close(code=4403, reason="Unauthorised WebSocket connection or invalid Origin.")
            return
        await ws.accept()
        await event_hub.connect(ws)
        try:
            await ws.send_json(
                {
                    "type": "welcome",
                    "server_time": svc.clock.now_ts(),
                    "role": principal.role,
                    "signer_mode": svc.settings.signer_mode,
                    "profile": classify_runtime_profile(svc.settings.signer_mode, str(monitor_state.get("port") or "")),
                }
            )
            while True:
                data = await ws.receive_text()
                if data == "ping":
                    await ws.send_json({"type": "pong", "server_time": svc.clock.now_ts()})
        except WebSocketDisconnect:
            pass
        finally:
            await event_hub.disconnect(ws)

    # --- Same-origin Built Frontend (web/dist) ---

    dist_dir = cfg.web_dist_dir
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path.startswith("ws/"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(dist_dir.resolve())):
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
