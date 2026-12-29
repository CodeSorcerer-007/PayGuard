"""Role-separated local authentication, CSRF protection, Host/Origin validation, and WS auth."""

from __future__ import annotations

import hmac
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Request, WebSocket, status

Role = Literal["owner", "agent", "viewer"]


@dataclass(frozen=True)
class Principal:
    role: Role
    caller_id: str
    owner_id: str
    auth_via: Literal["bearer", "cookie"]


@dataclass(frozen=True)
class WorkspaceCredentials:
    owner_token: str
    agent_token: str
    viewer_token: str
    csrf_secret: str


def load_or_create_credentials(path: Path) -> WorkspaceCredentials:
    """Persist random per-workspace credentials for owner, agent, and read-only viewer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        return WorkspaceCredentials(
            owner_token=data["owner_token"],
            agent_token=data["agent_token"],
            viewer_token=data["viewer_token"],
            csrf_secret=data["csrf_secret"],
        )
    creds = WorkspaceCredentials(
        owner_token=f"pg_own_{secrets.token_urlsafe(24)}",
        agent_token=f"pg_agt_{secrets.token_urlsafe(24)}",
        viewer_token=f"pg_vwr_{secrets.token_urlsafe(24)}",
        csrf_secret=secrets.token_urlsafe(24),
    )
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(
            fd,
            json.dumps(
                {
                    "owner_token": creds.owner_token,
                    "agent_token": creds.agent_token,
                    "viewer_token": creds.viewer_token,
                    "csrf_secret": creds.csrf_secret,
                },
                indent=2,
            ).encode("utf-8"),
        )
    finally:
        os.close(fd)
    return creds


def make_csrf_token(creds: WorkspaceCredentials, session_token: str) -> str:
    return hmac.new(creds.csrf_secret.encode("utf-8"), session_token.encode("utf-8"), "sha256").hexdigest()


def _match_token(creds: WorkspaceCredentials, token: str, owner_id: str, agent_id: str, via: Literal["bearer", "cookie"]) -> Principal | None:
    if hmac.compare_digest(token, creds.owner_token):
        return Principal(role="owner", caller_id=owner_id, owner_id=owner_id, auth_via=via)
    if hmac.compare_digest(token, creds.agent_token):
        return Principal(role="agent", caller_id=agent_id, owner_id=owner_id, auth_via=via)
    if hmac.compare_digest(token, creds.viewer_token):
        return Principal(role="viewer", caller_id=f"viewer_{owner_id}", owner_id=owner_id, auth_via=via)
    return None


def resolve_principal(
    request: Request,
    creds: WorkspaceCredentials,
    owner_id: str,
    agent_id: str,
    *,
    require_csrf: bool = False,
) -> Principal:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        principal = _match_token(creds, token, owner_id, agent_id, "bearer")
        if principal is not None:
            return principal
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid bearer token.")

    cookie_tok = request.cookies.get("pg_session")
    if cookie_tok:
        principal = _match_token(creds, cookie_tok, owner_id, agent_id, "cookie")
        if principal is not None:
            if require_csrf and request.method in ("POST", "PATCH", "PUT", "DELETE"):
                supplied = request.headers.get("X-CSRF-Token", "")
                expected = make_csrf_token(creds, cookie_tok)
                if not supplied or not hmac.compare_digest(supplied, expected):
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Missing or invalid CSRF token.")
            return principal

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")


def require_roles(principal: Principal, *allowed: Role) -> Principal:
    if principal.role not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{principal.role}' is not authorised for this action.",
        )
    return principal


def validate_origin(origin: str | None, allowed_origins: list[str]) -> bool:
    if not origin:
        return True
    return origin in allowed_origins


def authenticate_websocket(
    ws: WebSocket,
    creds: WorkspaceCredentials,
    owner_id: str,
    agent_id: str,
    allowed_origins: list[str],
) -> Principal | None:
    """Validate Origin header and session cookie / Sec-WebSocket-Protocol auth.

    Never accepts secrets in URL query parameters.
    """
    origin = ws.headers.get("origin")
    if origin is not None and origin not in allowed_origins:
        return None
    # Disallow secrets in query string explicitly.
    if "token" in ws.query_params or "auth" in ws.query_params:
        return None
    cookie_tok = ws.cookies.get("pg_session")
    if cookie_tok:
        return _match_token(creds, cookie_tok, owner_id, agent_id, "cookie")
    auth_header = ws.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        return _match_token(creds, auth_header[7:].strip(), owner_id, agent_id, "bearer")
    return None
