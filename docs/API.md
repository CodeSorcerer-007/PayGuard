# PayGuard Local API Reference

OpenAPI schema is published live at `http://127.0.0.1:8000/openapi.json` and `/docs`.

## Authentication & Security
- Three distinct roles with random per-workspace tokens in `<data_dir>/credentials.json`: `owner`, `agent`, `viewer`.
- Use `Authorization: Bearer <token>` for scripts/agent, or `POST /api/auth/login` (sets HttpOnly SameSite=Lax cookie; cookie writes require `X-CSRF-Token`).
- Cross-origin writes and invalid WebSocket `Origin` headers are rejected with `403`/`4403`. Secrets in URL query params are rejected.
- Single-origin loopback binding by default (`127.0.0.1:8000`). For private-LAN Pi viewing, place behind local HTTPS/WSS reverse proxy and share only the `viewer` token.

## Endpoints

| Role | Method & Path | Purpose |
| --- | --- | --- |
| Public | `GET /api/health` | Version, signer mode, server time, Ollama flag |
| Owner | `POST /api/tasks` | Parse natural-language prompt into editable draft (grants no authority) |
| Owner | `POST /api/permissions` | Persist `LIMIT` challenge and send `PG2 PRESENT` to signer |
| Owner / Viewer | `GET /api/permissions/{id}` | Inspect permission allowance, remaining uses, signature |
| Owner | `POST /api/permissions/{id}/revoke` | Revoke one active grant |
| Owner | `POST /api/transactions/{id}/revoke` | Cancel a pending `AWAITING_APPROVAL` transaction |
| Owner | `POST /api/stop` | Durable global Emergency Stop (advances `auth_generation`, revokes active grants) |
| Owner | `POST /api/resume` | Step 1 of recovery (requires physical 2 s Details hold on enrolled key) |
| Owner / Viewer | `GET /api/policy`, `PATCH /api/policy` | Read/update daily cap & per-tx policy (tighter policy applies immediately) |
| Owner / Agent / Viewer | `POST /api/tickets/search` | Search fixture offers (`origin`, `destination`, `travel_date`, `passengers`) |
| Owner / Agent | `POST /api/transactions` | Propose one purchase (`Idempotency-Key` header recommended) |
| Owner / Viewer | `GET /api/transactions`, `GET /api/transactions/{id}` | History (agent can read only its own requests) |
| Owner / Viewer | `GET /api/transactions/{id}/evidence` | Portable JSON evidence bundle with ordered chain + checkpoint |
| Owner / Viewer | `GET /api/trust-bundle` | Public verification keys (`trusted-public.json` format) |
| Owner / Viewer | `POST /api/verify` | Verify original or altered copy (`alter_amount_plus_one_rupee`) |
| Owner / Viewer | `GET /api/security/events?after_seq=N` | Sequence-ordered hash-chained audit events |
| Owner / Viewer | `GET /api/device/status`, `POST /api/device/pair` | Device fingerprint, display/stop health, explicit pairing |
| Demo Operator | `POST /api/transactions/{id}/simulate`, `POST /api/scenarios/run` | Real Attack Lab runs (disabled when `PG_DEMO_MODE=false`) |
| Demo Simulator | `POST /api/simulator/action` | Explicit simulator button events (disabled when `SIGNER_MODE=serial`) |
| Owner / Viewer | `WS /ws/dashboard` | Committed-only live event stream (cookie/header auth, Origin checked) |

## PowerShell Example

```powershell
$creds = Get-Content data\default\credentials.json | ConvertFrom-Json
$h = @{ Authorization = "Bearer $($creds.agent_token)"; "Idempotency-Key" = "demo-001" }
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/tickets/search -Method Post -Headers $h -ContentType "application/json" -Body '{"origin":"CHE","destination":"BLR"}'
```
